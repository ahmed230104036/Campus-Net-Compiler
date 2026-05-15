"""
Campus Net Compiler - Main Entry Point
Runs the full pipeline: Parse -> VLSM -> Generate Configs -> Digital Twin -> Validate
"""
import os
import sys
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("CampusNetCompiler")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BLUEPRINT_PATH = os.path.join(BASE_DIR, "blueprint", "campus.yaml")
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
CONFIG_DIR = os.path.join(OUTPUT_DIR, "configs")
REPORT_DIR = os.path.join(OUTPUT_DIR, "reports")

for d in [CONFIG_DIR, REPORT_DIR]:
    os.makedirs(d, exist_ok=True)

from engine.parser import BlueprintParser
from engine.vlsm import VLSMAllocator
from engine.config_generator import ConfigGenerator
from engine.validator import NetworkValidator
from twin.digital_twin import DigitalTwin


def run_pipeline(blueprint_path=BLUEPRINT_PATH):
    """Run the full pipeline and return results."""

    # Phase 1: Parse
    print("\n" + "=" * 55)
    print("  PHASE 1: Parsing Blueprint")
    print("=" * 55)
    parser = BlueprintParser(blueprint_path)
    blueprint = parser.parse()
    print(f"  Campus: {blueprint['campus']['name']}")
    print(f"  Departments: {len(blueprint['departments'])}, "
          f"Devices: {len(blueprint['devices'])}, Links: {len(blueprint['links'])}")

    # Phase 2: VLSM
    print("\n" + "=" * 55)
    print("  PHASE 2: VLSM Subnet Allocation")
    print("=" * 55)
    vlsm = VLSMAllocator(blueprint["campus"]["supernet"])
    allocations = vlsm.allocate(blueprint["departments"])
    print(f"\n{vlsm.get_summary_table()}")

    # Phase 3: Config Generation
    print("\n" + "=" * 55)
    print("  PHASE 3: Config Generation")
    print("=" * 55)
    config_gen = ConfigGenerator(TEMPLATE_DIR, CONFIG_DIR)
    generated = config_gen.generate_all(blueprint, allocations)
    print(f"  Generated {len(generated)} files:")
    for f in generated:
        print(f"    - {f}")

    # Phase 4: Digital Twin
    print("\n" + "=" * 55)
    print("  PHASE 4: Building Digital Twin")
    print("=" * 55)
    twin = DigitalTwin()
    twin.build_from_blueprint(blueprint, allocations)
    topo_path = os.path.join(OUTPUT_DIR, "topology.png")
    twin.draw_topology(topo_path)
    twin.export_state(os.path.join(OUTPUT_DIR, "twin_state.json"))
    print(f"  Topology saved: {topo_path}")

    # Phase 5: Validation
    print("\n" + "=" * 55)
    print("  PHASE 5: Network Validation")
    print("=" * 55)
    validator = NetworkValidator(twin)
    report = validator.run_all_tests()
    print(validator.get_text_report())
    validator.save_report(os.path.join(REPORT_DIR, "validation_report.json"))

    print("\n" + "=" * 55)
    print("  PIPELINE COMPLETE")
    print("=" * 55)
    print(f"  Configs:   {CONFIG_DIR}")
    print(f"  Reports:   {REPORT_DIR}")
    print(f"  Dashboard: python dashboard/app.py")
    print("=" * 55)

    return {"blueprint": blueprint, "allocations": allocations,
            "generated_files": generated, "twin": twin, "report": report}


def run_demo(twin, blueprint, allocations):
    """Run the demo scenario: resize + add ACL + link failure."""
    print("\n" + "=" * 55)
    print("  DEMO SCENARIO")
    print("=" * 55)

    # Demo 1: Change department size
    print("\n--- Demo 1: Resize Engineering from 200 to 350 users ---")
    for dept in blueprint["departments"]:
        if dept["name"] == "Engineering":
            dept["users"] = 350
    vlsm = VLSMAllocator(blueprint["campus"]["supernet"])
    new_allocs = vlsm.allocate(blueprint["departments"])
    print(f"\n{vlsm.get_summary_table()}")

    # Demo 2: Add ACL rule
    print("\n--- Demo 2: Block Library -> Server Farm ---")
    new_rule = {"action": "deny", "protocol": "ip",
                "source": "Library", "destination": "Server Farm", "log": True}
    for acl in blueprint.get("acls", []):
        if acl["name"] == "ALLOW_ADMIN_ONLY":
            acl["rules"].insert(0, new_rule)
            break

    # Rebuild twin with changes
    twin2 = DigitalTwin()
    twin2.build_from_blueprint(blueprint, new_allocs)
    check = twin2.check_acl_allows("Library", "Server Farm")
    print(f"  Library -> Server Farm: {'BLOCKED' if not check['allowed'] else 'ALLOWED'}")

    # Demo 3: Simulate uplink failure
    print("\n--- Demo 3: Fail Core-SW1 <-> Edge-Router ---")
    failure = twin2.simulate_link_failure("Core-SW1", "Edge-Router")
    print(f"  Network connected: {failure['network_connected']}")

    # Re-validate
    print("\n--- Re-running validation ---")
    validator = NetworkValidator(twin2)
    report = validator.run_all_tests()
    print(validator.get_text_report())

    twin2.draw_topology(os.path.join(OUTPUT_DIR, "topology_after_demo.png"),
                         "Topology After Demo")


if __name__ == "__main__":
    results = run_pipeline()

    if len(sys.argv) > 1 and sys.argv[1] == "--demo":
        run_demo(results["twin"], results["blueprint"], results["allocations"])
    else:
        print("\nRun demo? (y/n): ", end="")
        if input().strip().lower() == "y":
            run_demo(results["twin"], results["blueprint"], results["allocations"])
