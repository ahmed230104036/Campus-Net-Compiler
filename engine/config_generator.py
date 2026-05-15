"""
Config Generator - produces Cisco IOS configs and Linux firewall scripts
using Jinja2 templates.
"""
import os
import logging
from jinja2 import Environment, FileSystemLoader

logger = logging.getLogger("CampusNetCompiler.ConfigGen")


class ConfigGenerator:
    """Generates network device configs from blueprint data + VLSM allocations."""

    def __init__(self, template_dir, output_dir):
        self.template_dir = template_dir
        self.output_dir = output_dir
        self.env = Environment(
            loader=FileSystemLoader(template_dir),
            trim_blocks=True, lstrip_blocks=True,
        )
        self.generated_files = []
        os.makedirs(output_dir, exist_ok=True)

    def generate_all(self, blueprint, allocations):
        """Generate configs for every device in the blueprint."""
        logger.info("Starting config generation...")

        departments = blueprint.get("departments", [])
        links = blueprint.get("links", [])
        ospf = blueprint.get("ospf", {})
        nat = blueprint.get("nat", {})
        dhcp = blueprint.get("dhcp", {})
        firewall = blueprint.get("firewall", {})

        alloc_by_vlan = {a["vlan_id"]: a for a in allocations}
        resolved_acls = self._resolve_acls(blueprint.get("acls", []), allocations)

        for device in blueprint.get("devices", []):
            dtype = device.get("type", "")
            name = device["name"]

            if dtype == "access_switch":
                self._gen_access_switch(device, links, alloc_by_vlan, departments)

            elif dtype == "multilayer_switch":
                self._gen_multilayer_switch(device, links, alloc_by_vlan,
                                            departments, ospf, dhcp, resolved_acls)

            elif dtype == "router":
                self._gen_router(device, ospf, nat, resolved_acls)
                self._gen_roas(device, alloc_by_vlan, departments, ospf, nat, dhcp, resolved_acls)

            elif dtype == "linux_firewall":
                self._gen_firewall(device, firewall, allocations)

        logger.info(f"Generated {len(self.generated_files)} config files")
        return self.generated_files

    def _gen_access_switch(self, device, links, alloc_by_vlan, departments):
        vlans = device.get("vlans", [])
        vlan_info = []
        for vid in vlans:
            dept = next((d for d in departments if d.get("vlan_id") == vid), {})
            vlan_info.append({"id": vid, "name": dept.get("name", f"VLAN{vid}").replace(" ", "_")})

        trunk_links = [l for l in links
                       if (l["from"] == device["name"] or l["to"] == device["name"])
                       and l.get("type") == "trunk"]

        ctx = {"hostname": device["name"], "vlans": vlan_info,
               "trunk_links": trunk_links, "stp_priority": device.get("stp_priority", 32768)}
        self._render("switch_access.j2", f"{device['name']}.cfg", ctx)

    def _gen_multilayer_switch(self, device, links, alloc_by_vlan,
                                departments, ospf, dhcp, acls):
        vlan_info = []
        svi_info = []
        for dept in departments:
            vid = dept["vlan_id"]
            alloc = alloc_by_vlan.get(vid, {})
            vlan_info.append({"id": vid, "name": dept["name"].replace(" ", "_")})
            if alloc:
                helper = dhcp.get("server_ip", "") if vid in dhcp.get("relay_vlans", []) else ""
                svi_info.append({"vlan_id": vid, "name": dept["name"].replace(" ", "_"),
                                 "ip": alloc["gateway"], "mask": alloc["subnet_mask"],
                                 "description": dept.get("description", ""), "helper_address": helper})

        trunk_links = [l for l in links
                       if l["from"] == device["name"] or l["to"] == device["name"]]

        ctx = {"hostname": device["name"], "vlans": vlan_info, "svis": svi_info,
               "trunk_links": trunk_links, "stp_priority": device.get("stp_priority", 32768),
               "ospf": ospf, "acls": acls, "ip_routing": True}
        self._render("switch_distribution.j2", f"{device['name']}.cfg", ctx)

    def _gen_router(self, device, ospf, nat, acls):
        ctx = {"hostname": device["name"], "interfaces": device.get("interfaces", []),
               "ospf": ospf, "nat": nat, "acls": acls}
        self._render("router.j2", f"{device['name']}.cfg", ctx)

    def _gen_roas(self, device, alloc_by_vlan, departments, ospf, nat, dhcp, acls):
        subinterfaces = []
        for dept in departments:
            vid = dept["vlan_id"]
            alloc = alloc_by_vlan.get(vid, {})
            if alloc:
                helper = dhcp.get("server_ip", "") if vid in dhcp.get("relay_vlans", []) else ""
                subinterfaces.append({"vlan_id": vid, "ip": alloc["gateway"],
                                      "mask": alloc["subnet_mask"],
                                      "description": dept.get("description", ""),
                                      "helper_address": helper})

        ctx = {"hostname": f"{device['name']}-ROAS", "trunk_interface": "GigabitEthernet0/1",
               "subinterfaces": subinterfaces, "ospf": ospf, "nat": nat, "acls": acls}
        self._render("router_on_a_stick.j2", f"{device['name']}-ROAS.cfg", ctx)

    def _gen_firewall(self, device, firewall, allocations):
        alloc_by_dept = {a["department"]: a for a in allocations}
        resolved_rules = []
        for rule in firewall.get("rules", []):
            r = dict(rule)
            if "source" in r and r["source"] in alloc_by_dept:
                r["source_subnet"] = alloc_by_dept[r["source"]]["subnet"]
            resolved_rules.append(r)

        ctx = {"hostname": device["name"],
               "default_policy": firewall.get("default_policy", "DROP"),
               "rules": resolved_rules}
        self._render("firewall.j2", f"{device['name']}.sh", ctx)

    def _resolve_acls(self, acls, allocations):
        """Convert department names in ACL rules to actual subnet addresses."""
        alloc_by_dept = {a["department"]: a for a in allocations}
        resolved = []
        for acl in acls:
            racl = {"name": acl["name"], "type": acl["type"], "rules": []}
            for rule in acl.get("rules", []):
                r = dict(rule)
                src = rule.get("source", "any")
                dst = rule.get("destination", "any")
                r["source_network"] = alloc_by_dept[src]["network"] if src in alloc_by_dept else src
                r["source_wildcard"] = alloc_by_dept[src]["wildcard"] if src in alloc_by_dept else ""
                r["dest_network"] = alloc_by_dept[dst]["network"] if dst in alloc_by_dept else dst
                r["dest_wildcard"] = alloc_by_dept[dst]["wildcard"] if dst in alloc_by_dept else ""
                racl["rules"].append(r)
            resolved.append(racl)
        return resolved

    def _render(self, template_name, output_name, context):
        """Render a Jinja2 template and save to file."""
        try:
            template = self.env.get_template(template_name)
            config = template.render(**context)
            path = os.path.join(self.output_dir, output_name)
            with open(path, "w", encoding="utf-8") as f:
                f.write(config)
            self.generated_files.append(output_name)
            logger.info(f"  Generated: {output_name}")
        except Exception as e:
            logger.error(f"  Failed: {output_name} - {e}")
