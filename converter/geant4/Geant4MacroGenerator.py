import converter.geant4.utils as utils
from typing import Dict, Any, List
from converter.common import convert_beam_energy, extract_atomic_number, extract_mass_number, is_heavy_ion
from converter.scoring_errors import output_detector_error, output_zone_error, quantity_filter_error

# skipcq: PYL-W0511
# TODO geantino names needs better mapping or handling
GEANT4_PARTICLE_MAP = {
    2112: {"name": "neutron", "allowed_units": ["MeV", "MeV/nucl"], "target_unit": "MeV"},
    2212: {"name": "proton", "allowed_units": ["MeV", "MeV/nucl"], "target_unit": "MeV"},
    22: {"name": "gamma", "allowed_units": ["MeV"], "target_unit": "MeV"},
    11: {"name": "e-", "allowed_units": ["MeV"], "target_unit": "MeV"},
    -11: {"name": "e+", "allowed_units": ["MeV"], "target_unit": "MeV"},
    1000020040: {"name": "alpha", "allowed_units": ["MeV", "MeV/nucl"], "target_unit": "MeV"},
    13: {"name": "mu-", "allowed_units": ["MeV"], "target_unit": "MeV"},
    -13: {"name": "mu+", "allowed_units": ["MeV"], "target_unit": "MeV"},
    -211: {"name": "pi-", "allowed_units": ["MeV"], "target_unit": "MeV"},
    211: {"name": "pi+", "allowed_units": ["MeV"], "target_unit": "MeV"},
    # 1000060120: {
    #     "name": "geantino",
    #     "allowed_units": ["MeV"],
    #     "target_unit": "MeV"
    # }
}

# Light ions predefined in Geant4 under their own names (G4IonTable::GetIon returns them for these Z, A)
GEANT4_LIGHT_ION_NAMES = {
    1000010020: "deuteron",
    1000010030: "triton",
    1000020030: "He3",
    1000020040: "alpha",
}

# Element symbols indexed by Z - 1, must match G4IonTable::elementName
ELEMENT_SYMBOLS = (
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca "
    "Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr "
    "Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
    "Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg "
    "Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm "
    "Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og"
).split()

GEANT4_QUANTITY_MAP = {
    "DoseGy": "doseDeposit",
    "Energy": "energyDeposit",
    "Fluence": "cellFlux",
    "KineticEnergySpectrum": "cellFlux",
}


def needs_ion_creation(pdg: int) -> bool:
    """Heavy ions other than predefined light ions exist only after G4IonTable creates them."""
    return is_heavy_ion(pdg) and pdg not in GEANT4_LIGHT_ION_NAMES


def get_particle_name(pdg: int) -> str:
    """Map PDG code to the Geant4 particle name accepted by /score/filter/particle."""
    if pdg in GEANT4_PARTICLE_MAP:
        return GEANT4_PARTICLE_MAP[pdg]["name"]
    if pdg in GEANT4_LIGHT_ION_NAMES:
        return GEANT4_LIGHT_ION_NAMES[pdg]
    if is_heavy_ion(pdg):
        z = extract_atomic_number(pdg)
        a = extract_mass_number(pdg)
        if 1 <= z <= len(ELEMENT_SYMBOLS) and a >= z:
            return f"{ELEMENT_SYMBOLS[z - 1]}{a}"
    raise ValueError(f"Invalid particle pdg={pdg}")


class Geant4MacroGenerator:
    """Generate Geant4 mac (beam + scoring + run)."""

    def __init__(self, data: Dict[str, Any]) -> None:
        """Initialize with JSON data."""
        self.data = data
        self.lines: List[str] = []
        self.probe_histograms: List[Dict[str, Any]] = []
        self.probe_counter = 0

    def generate(self) -> str:
        """Generate full Geant4 macro content."""
        self._append_initialization()
        self._append_scoring()
        self._append_histograms()
        self._append_run()
        self._append_results()
        return "\n".join(self.lines)

    def _append_initialization(self) -> None:
        """Append particle source and run initialization."""
        beam = self.data.get("beam", {})
        particle_pdg = beam.get("particle_PDG", 2212)
        pos = beam.get("position", [0, 0, 0])
        direction = beam.get("direction", [0, 0, 1])

        a = GEANT4_PARTICLE_MAP.get(particle_pdg, {}).get("a", 1)
        z = GEANT4_PARTICLE_MAP.get(particle_pdg, {}).get("z", a)

        self.lines.extend(
            [
                "/run/initialize\n",
                "##########################################",
                "####### Particle Source definition #######",
                "##########################################\n",
                "/gps/verbose 0",
                f"/gps/position {pos[0]} {pos[1]} {pos[2]} cm",
            ]
        )
        self._append_filter_ions_creation()
        if is_heavy_ion(particle_pdg):
            a = extract_mass_number(particle_pdg)
            z = extract_atomic_number(particle_pdg)
            particle_parser_metadata = {
                "name": "ion",
                "a": a,
                "allowed_units": ["MeV", "MeV/nucl"],
                "target_unit": "MeV",
            }
            self.lines.extend(["/gps/particle ion", f"/gps/ion {z} {a} 0 0"])
        else:
            if particle_pdg not in GEANT4_PARTICLE_MAP or "name" not in GEANT4_PARTICLE_MAP[particle_pdg]:
                raise ValueError(f"Invalid particle pdg={particle_pdg}")
            name = GEANT4_PARTICLE_MAP[particle_pdg]["name"]
            self.lines.append(f"/gps/particle {name}")
            particle_parser_metadata = GEANT4_PARTICLE_MAP[particle_pdg]
        input_energy = beam["energy"]
        input_energy_unit = beam.get("energyUnit", "MeV")
        energy, _, energy_scale_factor = convert_beam_energy(particle_parser_metadata, input_energy, input_energy_unit)
        sigma = beam.get("energySpread", 0) * energy_scale_factor
        energy_high = beam.get("energyHighCutoff", 1000) * energy_scale_factor
        energy_min = beam.get("energyLowCutoff", 0) * energy_scale_factor
        self._append_beam_shape(beam)
        self.lines.extend(
            [
                f"/gps/direction {direction[0]} {direction[1]} {direction[2]}",
                "/gps/ene/type Gauss",
                f"/gps/ene/mono {energy} MeV",
                f"/gps/ene/sigma {sigma} MeV",
                f"/gps/ene/max {energy_high} MeV\n/gps/ene/min {energy_min} MeV\n",
            ]
        )

    def _append_filter_ions_creation(self) -> None:
        """
        Create heavy ions used in scoring filters, as /score/filter/particle only looks ions up by name.
        /gps/ion overrides the source particle, so it must precede the beam particle definition.
        Assumes a serial Geant4 build: in MT /gps/ion does not create ions on the master thread.
        """
        filters = self.data.get("scoringManager", {}).get("filters", [])
        ion_pdgs = sorted(
            {pdg for f in filters for pdg in f.get("data", {}).get("particle_PDGs", []) if needs_ion_creation(pdg)}
        )
        if not ion_pdgs:
            return
        self.lines.append("/gps/particle ion")
        for pdg in ion_pdgs:
            self.lines.append(f"/gps/ion {extract_atomic_number(pdg)} {extract_mass_number(pdg)} 0 0")

    def _append_beam_shape(self, beam: Dict[str, Any]) -> None:
        """Set particle source shape and set its dimensions"""
        shape_data = beam.get("sigma", {})
        shape_type = shape_data.get("type", None)
        x = shape_data.get("x", 0)
        y = shape_data.get("y", 0)
        if shape_type == "Flat circular":
            self.lines.append("/gps/pos/type Plane")
            self.lines.append("/gps/pos/shape Circle")
            if y > 0:  # y defines radius, see SHIELD-HIT12A implementation
                self.lines.append(f"/gps/pos/radius {y} cm")
        elif shape_type == "Flat square":
            self.lines.append("/gps/pos/type Plane")
            self.lines.append("/gps/pos/shape Rectangle")
            if x > 0:
                self.lines.append(f"/gps/pos/halfx {x} cm")
            if y > 0:
                self.lines.append(f"/gps/pos/halfy {y} cm")
        else:  # default to type == "Gaussian"
            self.lines.append("/gps/pos/type Beam")
            if x > 0:
                self.lines.append(f"/gps/pos/sigma_x {x} cm")
            if y > 0:
                self.lines.append(f"/gps/pos/sigma_y {y} cm")

    # -------------------- Scoring --------------------
    def _append_scoring(self) -> None:
        """Append all detector scoring blocks."""
        self.lines.extend(
            [
                "##########################################",
                "################ Scoring #################",
                "##########################################\n",
            ]
        )

        detectors = {d["uuid"]: d for d in self.data.get("detectorManager", {}).get("detectors", [])}
        outputs = self.data.get("scoringManager", {}).get("outputs", [])
        filters = {f["uuid"]: f for f in self.data.get("scoringManager", {}).get("filters", [])}

        detector_quantities: Dict[str, List[Dict[str, Any]]] = {}
        for output in outputs:
            if output.get("scoringType") == "ZONE":
                raise output_zone_error(output.get("name", ""), "Geant4")
            detector_uuid = output.get("detectorUuid")
            if detector_uuid not in detectors:
                raise output_detector_error(output.get("name", ""), detector_uuid)
            for quantity in output.get("quantities", []):
                if "filter" in quantity and quantity["filter"] not in filters:
                    raise quantity_filter_error(quantity.get("name", ""), output.get("name", ""), quantity["filter"])
            detector_quantities.setdefault(detector_uuid, []).extend(output.get("quantities", []))

        for detector_uuid, quantities in detector_quantities.items():
            self._append_detector_scoring(detectors[detector_uuid], quantities, filters)

    def _append_detector_scoring(
        self, detector: Dict[str, Any], quantities: List[Dict[str, Any]], filters: Dict[str, Any]
    ) -> None:
        """Append scoring for a single detector including mesh/probe and quantities."""
        name = utils.get_detector_name(detector)
        geom = detector.get("geometryData", {})
        geom_type = geom.get("geometryType", "Box")
        params = geom.get("parameters", {})
        pos_det = geom.get("position", [0, 0, 0])

        is_probe = any(q.get("keyword") == "KineticEnergySpectrum" for q in quantities)

        if is_probe:
            self._append_probe(detector, geom_type, params, pos_det)
        else:
            self._append_mesh(detector, geom_type, params, pos_det)

        for quantity in quantities:
            self._append_quantity(quantity, filters, name)

        self.lines.append("/score/close\n")

    def _append_mesh(
        self, detector: Dict[str, Any], geom_type: str, params: Dict[str, Any], pos_det: List[float]
    ) -> None:
        """Append a mesh (cylinder or box) for a detector, if it's not a cylinder box will be added"""
        name = utils.get_detector_name(detector)
        if geom_type.lower() in ["cyl", "cylinder"]:
            self.lines.append(f"/score/create/cylinderMesh {name}")
            self.lines.append(f"/score/mesh/translate/xyz {pos_det[0]} {pos_det[1]} {pos_det[2]} cm")
            radius = params.get("radius", 1)
            depth = params.get("depth", 1)
            n_radial = params.get("radialSegments", 1)
            n_z = params.get("zSegments", 1)
            self.lines.append(f"/score/mesh/cylinderSize {radius} {depth / 2} cm")
            self.lines.append(f"/score/mesh/nBin {n_radial} {n_z} 1")
        else:
            self.lines.append(f"/score/create/boxMesh {name}")
            self.lines.append(f"/score/mesh/translate/xyz {pos_det[0]} {pos_det[1]} {pos_det[2]} cm")
            width = params.get("width", 1)
            height = params.get("height", 1)
            depth = params.get("depth", 1)
            n_x = params.get("xSegments", 1)
            n_y = params.get("ySegments", 1)
            n_z = params.get("zSegments", 1)
            self.lines.append(f"/score/mesh/boxSize {width / 2} {height / 2} {depth / 2} cm")
            self.lines.append(f"/score/mesh/nBin {n_x} {n_y} {n_z}")

    def _append_probe(
        self, detector: Dict[str, Any], geom_type: str, params: Dict[str, Any], pos_det: List[float]
    ) -> None:
        """Append a probe scoring for KineticEnergySpectrum quantities."""
        name = utils.get_detector_name(detector)
        size = (
            params.get("radius", 1)
            if geom_type.lower() in ["cyl", "cylinder"]
            else max(params.get("width", 1), params.get("height", 1), params.get("depth", 1))
        )
        self.lines.append(f"/score/create/probe {name} {size / 2} cm")
        self.lines.append(f"/score/probe/locate {pos_det[0]} {pos_det[1]} {pos_det[2]} cm")

    def _append_quantity(self, quantity: Dict[str, Any], filters: Dict[str, Any], detector_name: str) -> None:
        """Append a quantity and its filter for a detector."""
        keyword = quantity.get("keyword", "")
        qname = quantity.get("name", keyword)
        mapped_keyword = GEANT4_QUANTITY_MAP.get(keyword, keyword.lower())
        self.lines.append(f"/score/quantity/{mapped_keyword} {qname}")

        if keyword == "KineticEnergySpectrum":
            self.probe_histograms.append(
                {
                    "quantity": qname,
                    "detector": detector_name,
                    "bins": quantity.get("histogramNBins", 1),
                    "min": quantity.get("histogramMin", 0),
                    "max": quantity.get("histogramMax", 1),
                    "unit": quantity.get("histogramUnit", "MeV"),
                    "XScale": quantity.get("histogramXScale", "none"),
                    "XBinScheme": quantity.get("histogramXBinScheme", "linear"),
                }
            )

        filter_uuid = quantity.get("filter")
        if filter_uuid and filter_uuid in filters:
            filter_particles = filters[filter_uuid]
            particle_pdgs = filter_particles.get("data", {}).get("particle_PDGs", [])
            if particle_pdgs:
                particle_names = " ".join(get_particle_name(pdg) for pdg in particle_pdgs)
                self.lines.append(f"/score/filter/particle {filter_particles['name']} {particle_names}")

    # -------------------- The histogram for KineticEnergySpectrum --------------------
    def _append_histograms(self) -> None:
        """Append a histogram for KineticEnergySpectrum probe"""
        for hist in self.probe_histograms:
            qname = hist["quantity"]
            det_name = hist["detector"]
            arbitrary_name = f"{qname}_differential_{self.probe_counter}"
            self.lines.append(
                f"/analysis/h1/create {qname}_{self.probe_counter} {arbitrary_name} {hist['bins']} "
                f"{hist['min']} {hist['max']} {hist['unit']} {hist['XScale']} {hist['XBinScheme']}"
            )
            self.lines.append(f"/score/fill1D {self.probe_counter} {det_name} {qname}")
            self.probe_counter += 1

    # -------------------- Run --------------------
    def _append_run(self) -> None:
        """Append run section"""
        beam = self.data.get("beam", {})
        self.lines.extend(
            [
                "\n##########################################",
                "################## Run ###################",
                "##########################################\n",
                f"/run/beamOn {beam.get('numberOfParticles', 10000)}\n",
            ]
        )

    # -------------------- Results --------------------
    def _append_results(self) -> None:
        """Append results section"""
        detectors = {d["uuid"]: d for d in self.data.get("detectorManager", {}).get("detectors", [])}
        outputs = self.data.get("scoringManager", {}).get("outputs", [])

        self.lines.extend(
            [
                "##########################################",
                "############ Collect results #############",
                "##########################################\n",
            ]
        )

        for output in outputs:
            detector_uuid = output.get("detectorUuid")
            detector = detectors.get(detector_uuid)
            if not detector:
                continue
            name = utils.get_detector_name(detector)
            for quantity in output.get("quantities", []):
                qname = quantity.get("name", quantity.get("keyword", "UnknownQuantity"))
                filename = f"{name}_{qname}.txt"
                self.lines.append(f"/score/dumpQuantityToFile {name} {qname} {filename}")
