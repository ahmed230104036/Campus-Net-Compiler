"""
Validation Engine - runs automated network tests on the Digital Twin.
"""
import networkx as nx
import json
import os
import logging
from datetime import datetime

logger = logging.getLogger("CampusNetCompiler.Validator")


class NetworkValidator:
    """Runs reachability, isolation, STP, OSPF, and redundancy tests."""

    def __init__(self, digital_twin):
        self.twin = digital_twin
        self.results = []
        self.passed = 0
        self.failed = 0

    def run_all_tests(self):
        """Run all validation tests and return a report."""
        logger.info("=" * 50)
        logger.info("Running Network Validation Tests...")
        self.results, self.passed, self.failed = [], 0, 0

        self._test_same_vlan_reachability()
        self._test_inter_vlan_routing()
        self._test_acl_isolation()
        self._test_stp_root()
        self._test_gateways()
        self._test_connectivity()
        self._test_ospf()
        self._test_redundancy()

        total = self.passed + self.failed
        logger.info(f"Tests Complete: {self.passed}/{total} passed, {self.failed} failed")
        return self.get_report()

    def _test_same_vlan_reachability(self):
        for vid, info in self.twin.vlans.items():
            r = self.twin.check_reachability(vid, vid)
            self._record(f"Same-VLAN: VLAN {vid} ({info['name']})",
                         "Reachability", r.get("reachable", False), r)

    def _test_inter_vlan_routing(self):
        vids = list(self.twin.vlans.keys())
        for i in range(len(vids)):
            for j in range(i+1, len(vids)):
                v1, v2 = vids[i], vids[j]
                n1, n2 = self.twin.vlans[v1]["name"], self.twin.vlans[v2]["name"]
                r = self.twin.check_reachability(v1, v2)
                self._record(f"Inter-VLAN: {n1} (VLAN {v1}) <-> {n2} (VLAN {v2})",
                             "Inter-VLAN", r.get("reachable", False), r)

    def _test_acl_isolation(self):
        # Dynamically test ACLs defined in the blueprint
        if not self.twin.acls:
            self._record("ACL: No ACLs defined to test", "Security", True, {})
            return
            
        tested = 0
        for acl in self.twin.acls:
            for rule in acl.get("rules", []):
                src = rule.get("source", "any")
                dst = rule.get("destination", "any")
                action = rule.get("action", "permit")
                
                # Only test specific rules, skip generic 'any any' for reports to keep it clean
                if src != "any" and dst != "any":
                    r = self.twin.check_acl_allows(src, dst)
                    expected = (action == "permit")
                    passed = (r.get("allowed") == expected)
                    self._record(f"ACL [{acl['name']}]: {src} -> {dst} (Expected: {action.upper()})",
                                 "Security", passed, r)
                    tested += 1
                    
        if tested == 0:
            self._record("ACL: Only generic ANY rules found", "Security", True, {})

    def _test_stp_root(self):
        switches = [(n, d.get("stp_priority", 32768))
                    for n, d in self.twin.graph.nodes(data=True)
                    if d.get("type") in ("multilayer_switch", "access_switch")]
        if switches:
            root = min(switches, key=lambda x: x[1])
            self._record(f"STP Root Bridge: {root[0]} (lowest priority: {root[1]})",
                         "STP", True,
                         {"root": root[0], "priority": root[1]})
        else:
            self._record("STP: No switches found in topology", "STP", False, {})

    def _test_gateways(self):
        for vid, alloc in self.twin.allocations.items():
            dept = alloc.get("department", "")
            gw = alloc.get("gateway", "")
            self._record(f"Gateway: VLAN {vid} ({dept}) -> {gw}",
                         "Gateway", bool(gw), {"vlan": vid, "gateway": gw})

    def _test_connectivity(self):
        up = self.twin._get_up_graph()
        connected = nx.is_connected(up)
        self._record("Network Connectivity: All devices reachable",
                     "Connectivity", connected,
                     {"connected": connected, "components": nx.number_connected_components(up)})

    def _test_ospf(self):
        for name, dev in self.twin.devices.items():
            if dev.get("type") in ("multilayer_switch", "router"):
                routes = self.twin.routes.get(name, [])
                self._record(f"OSPF: {name} has routing table",
                             "OSPF", len(routes) > 0, {"routes": len(routes)})

    def _test_redundancy(self):
        up = self.twin._get_up_graph()
        critical = []
        for u, v in list(up.edges()):
            g = up.copy()
            g.remove_edge(u, v)
            if not nx.is_connected(g):
                critical.append(f"{u} <-> {v}")
        self._record("Redundancy: No single point of failure",
                     "Redundancy", len(critical) == 0, {"critical_links": critical})

    def _record(self, name, category, passed, details):
        status = "PASS" if passed else "FAIL"
        if passed: self.passed += 1
        else: self.failed += 1
        self.results.append({"name": name, "category": category,
                             "status": status, "passed": passed, "details": details})
        icon = "PASS" if passed else "FAIL"
        logger.info(f"  [{icon}] {name}")

    def get_report(self):
        total = self.passed + self.failed
        return {
            "timestamp": datetime.now().isoformat(),
            "summary": {"total": total, "passed": self.passed, "failed": self.failed,
                         "pass_rate": f"{(self.passed/total*100):.1f}%" if total else "N/A"},
            "tests": self.results,
        }

    def save_report(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.get_report(), f, indent=2, default=str)

    def get_text_report(self):
        report = self.get_report()
        s = report["summary"]
        lines = ["=" * 55, "  NETWORK VALIDATION REPORT", "=" * 55, "",
                 f"  Total: {s['total']}  |  Passed: {s['passed']}  |  "
                 f"Failed: {s['failed']}  |  Rate: {s['pass_rate']}", "", "-" * 55]
        cat = ""
        for t in report["tests"]:
            if t["category"] != cat:
                cat = t["category"]
                lines.append(f"\n  [{cat.upper()}]")
            icon = "PASS" if t["passed"] else "FAIL"
            lines.append(f"    [{icon}] {t['name']}")
        lines.append("\n" + "=" * 55)
        return "\n".join(lines)
