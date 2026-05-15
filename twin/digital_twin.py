"""
Digital Twin - NetworkX-based network model for simulation and visualization.
"""
import networkx as nx
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import json
import logging
from datetime import datetime

logger = logging.getLogger("CampusNetCompiler.DigitalTwin")

DEVICE_COLORS = {
    "router": "#E74C3C", "multilayer_switch": "#3498DB",
    "access_switch": "#2ECC71", "linux_firewall": "#F39C12",
}
LAYER_Y = {"edge": 3, "distribution": 2, "access": 1}


class DigitalTwin:
    """Network model that stores devices, links, VLANs, routes, and ACLs."""

    def __init__(self):
        self.graph = nx.Graph()
        self.devices = {}
        self.routes = {}
        self.acls = []
        self.vlans = {}
        self.allocations = {}
        self.logs = []
        self.failed_links = []

    def build_from_blueprint(self, blueprint, allocations):
        """Build the network graph from blueprint data."""
        logger.info("Building Digital Twin...")

        for alloc in allocations:
            self.allocations[alloc["vlan_id"]] = alloc

        # Add devices as nodes
        for dev in blueprint.get("devices", []):
            self.graph.add_node(dev["name"], type=dev.get("type"),
                                layer=dev.get("layer"),
                                stp_priority=dev.get("stp_priority", 32768),
                                vlans=dev.get("vlans", []))
            self.devices[dev["name"]] = dev

        # Add links as edges
        for link in blueprint.get("links", []):
            self.graph.add_edge(link["from"], link["to"],
                                type=link.get("type"), status="up",
                                allowed_vlans=link.get("allowed_vlans", []))

        # Store VLAN info
        for dept in blueprint.get("departments", []):
            alloc = self.allocations.get(dept["vlan_id"], {})
            self.vlans[dept["vlan_id"]] = {
                "name": dept["name"], "vlan_id": dept["vlan_id"],
                "users": dept["users"],
                "subnet": alloc.get("subnet", "N/A"),
                "gateway": alloc.get("gateway", "N/A"),
            }

        self.acls = blueprint.get("acls", [])
        self._build_routes(blueprint.get("ospf", {}))
        self._log("Digital Twin built successfully")

    def _build_routes(self, ospf):
        """Build a simple routing table for L3 devices."""
        for name, dev in self.devices.items():
            if dev.get("type") in ("multilayer_switch", "router"):
                routes = []
                for vid, alloc in self.allocations.items():
                    intf = f"Vlan{vid}" if dev["type"] == "multilayer_switch" else f"Gi0/1.{vid}"
                    routes.append({"network": alloc["subnet"], "type": "C",
                                   "next_hop": "directly connected", "interface": intf})
                if ospf:
                    routes.append({"network": "0.0.0.0/0", "type": "O*E2",
                                   "next_hop": "via Edge-Router", "interface": "Gi0/1"})
                self.routes[name] = routes

    # --- Simulation ---

    def simulate_link_failure(self, dev1, dev2):
        """Simulate a link going down between two devices."""
        if not self.graph.has_edge(dev1, dev2):
            return {"error": f"No link between {dev1} and {dev2}"}

        self.graph.edges[dev1, dev2]["status"] = "down"
        self.failed_links.append((dev1, dev2))
        self._log(f"LINK FAILURE: {dev1} <-> {dev2}")

        up_graph = self._get_up_graph()
        return {
            "failed_link": f"{dev1} <-> {dev2}",
            "network_connected": nx.is_connected(up_graph),
            "isolated_devices": list(nx.isolates(up_graph)),
            "components": nx.number_connected_components(up_graph),
        }

    def restore_link(self, dev1, dev2):
        """Restore a failed link."""
        if self.graph.has_edge(dev1, dev2):
            self.graph.edges[dev1, dev2]["status"] = "up"
            if (dev1, dev2) in self.failed_links:
                self.failed_links.remove((dev1, dev2))
            self._log(f"LINK RESTORED: {dev1} <-> {dev2}")

    # --- Reachability checks ---

    def check_reachability(self, src_vlan, dst_vlan):
        """Check if traffic can flow between two VLANs."""
        up_graph = self._get_up_graph()
        src_devs = [n for n, d in self.graph.nodes(data=True) if src_vlan in d.get("vlans", [])]
        dst_devs = [n for n, d in self.graph.nodes(data=True) if dst_vlan in d.get("vlans", [])]
        l3_devs = [n for n, d in self.graph.nodes(data=True)
                   if d.get("type") in ("multilayer_switch", "router")]

        if not src_devs:
            return {"reachable": False, "reason": f"No device carries VLAN {src_vlan}"}
        if not dst_devs:
            return {"reachable": False, "reason": f"No device carries VLAN {dst_vlan}"}

        # Same VLAN = L2 check
        if src_vlan == dst_vlan:
            for s in src_devs:
                for d in dst_devs:
                    if s in up_graph and d in up_graph and nx.has_path(up_graph, s, d):
                        return {"reachable": True, "type": "L2",
                                "path": nx.shortest_path(up_graph, s, d)}
            return {"reachable": False, "reason": "No L2 path"}

        # Different VLAN = need L3 device
        for s in src_devs:
            for l3 in l3_devs:
                for d in dst_devs:
                    try:
                        if all(x in up_graph for x in [s, l3, d]):
                            p1 = nx.shortest_path(up_graph, s, l3)
                            p2 = nx.shortest_path(up_graph, l3, d)
                            return {"reachable": True, "type": "L3 (Inter-VLAN)",
                                    "path": p1 + p2[1:], "routing_device": l3}
                    except nx.NetworkXNoPath:
                        continue
        return {"reachable": False, "reason": "No L3 path between VLANs"}

    def check_acl_allows(self, src_dept, dst_dept):
        """Check if ACLs allow traffic between departments."""
        for acl in self.acls:
            for rule in acl.get("rules", []):
                src = rule.get("source", "any")
                dst = rule.get("destination", "any")
                if (src == src_dept or src == "any") and (dst == dst_dept or dst == "any"):
                    allowed = rule["action"] == "permit"
                    return {"allowed": allowed, "acl_name": acl["name"], "rule": rule,
                            "reason": f"{'Permitted' if allowed else 'Blocked'} by {acl['name']}"}
        return {"allowed": True, "acl_name": "implicit", "rule": "permit any any"}

    # --- Visualization ---

    def draw_topology(self, output_path="topology.png", title="Campus Network Topology"):
        """Draw and save the network topology diagram."""
        fig, ax = plt.subplots(1, 1, figsize=(16, 10))
        fig.patch.set_facecolor('#1a1a2e')
        ax.set_facecolor('#1a1a2e')

        # Position nodes by layer
        pos = {}
        layer_nodes = {"edge": [], "distribution": [], "access": []}
        for node, data in self.graph.nodes(data=True):
            layer = data.get("layer", "access")
            if layer in layer_nodes:
                layer_nodes[layer].append(node)
        for layer, nodes in layer_nodes.items():
            y = LAYER_Y.get(layer, 0)
            for i, node in enumerate(nodes):
                pos[node] = ((i - (len(nodes)-1)/2) * 3, y)

        # Draw edges
        up = [(u,v) for u,v,d in self.graph.edges(data=True) if d.get("status")=="up"]
        down = [(u,v) for u,v,d in self.graph.edges(data=True) if d.get("status")=="down"]
        nx.draw_networkx_edges(self.graph, pos, edgelist=up, edge_color='#00d2ff', width=2.5, ax=ax)
        nx.draw_networkx_edges(self.graph, pos, edgelist=down, edge_color='#ff4444',
                               width=2.5, style='dashed', ax=ax)

        # Draw nodes by type
        for dtype, color in DEVICE_COLORS.items():
            nlist = [n for n,d in self.graph.nodes(data=True) if d.get("type")==dtype]
            if nlist:
                nx.draw_networkx_nodes(self.graph, pos, nodelist=nlist, node_color=color,
                                       node_size=2000, edgecolors='white', linewidths=2, ax=ax)

        nx.draw_networkx_labels(self.graph, pos, font_size=8, font_weight='bold',
                                font_color='white', ax=ax)

        # Edge labels
        elabels = {}
        for u,v,d in self.graph.edges(data=True):
            label = d.get("type","")
            if d.get("status")=="down": label += " X"
            elabels[(u,v)] = label
        nx.draw_networkx_edge_labels(self.graph, pos, edge_labels=elabels,
                                     font_size=7, font_color='#aaaaaa', ax=ax)

        # Legend
        handles = [mpatches.Patch(color=c, label=t.replace("_"," ").title())
                   for t,c in DEVICE_COLORS.items()
                   if any(d.get("type")==t for _,d in self.graph.nodes(data=True))]
        handles += [mpatches.Patch(color='#00d2ff', label='Link Up'),
                    mpatches.Patch(color='#ff4444', label='Link Down')]
        ax.legend(handles=handles, loc='upper left', fontsize=9,
                  facecolor='#16213e', edgecolor='#0f3460', labelcolor='white')

        ax.set_title(title, fontsize=16, fontweight='bold', color='white', pad=20)
        for ln, yp in LAYER_Y.items():
            ax.text(-8, yp, f"-- {ln.upper()} --", fontsize=10, color='#888',
                    ha='left', va='center', fontstyle='italic')
        ax.axis('off')
        plt.tight_layout()
        plt.savefig(output_path, dpi=150, bbox_inches='tight', facecolor=fig.get_facecolor())
        plt.close()

    # --- State export ---

    def get_state(self):
        """Return the full state of the digital twin as a dictionary."""
        return {
            "timestamp": datetime.now().isoformat(),
            "devices": {n: {"type": self.graph.nodes[n].get("type"),
                            "layer": self.graph.nodes[n].get("layer"),
                            "neighbors": list(self.graph.neighbors(n))}
                        for n in self.graph.nodes()},
            "links": [{"from": u, "to": v, **d} for u,v,d in self.graph.edges(data=True)],
            "vlans": self.vlans, "allocations": self.allocations,
            "routes": self.routes, "acls": self.acls,
            "failed_links": self.failed_links, "logs": self.logs[-20:],
        }

    def export_state(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.get_state(), f, indent=2, default=str)

    def _get_up_graph(self):
        """Return a subgraph with only 'up' links."""
        g = nx.Graph()
        for u,v,d in self.graph.edges(data=True):
            if d.get("status") == "up":
                g.add_edge(u, v)
        for n in self.graph.nodes():
            if n not in g:
                g.add_node(n)
        return g

    def _log(self, msg):
        self.logs.append(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")
