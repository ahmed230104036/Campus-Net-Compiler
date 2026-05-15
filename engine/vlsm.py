"""
VLSM Subnet Allocator - assigns subnets based on department user counts.
Uses Variable Length Subnet Masking for efficient IP allocation.
"""
import ipaddress
import math
import logging

logger = logging.getLogger("CampusNetCompiler.VLSM")


class VLSMAllocator:
    """Allocates subnets using VLSM based on number of users per department."""

    def __init__(self, supernet):
        self.supernet = ipaddress.ip_network(supernet, strict=False)
        self.allocations = []
        self.errors = []

    def allocate(self, departments):
        """Allocate a subnet for each department. Largest departments first."""
        logger.info(f"VLSM allocation from supernet: {self.supernet}")

        # Sort by users descending (VLSM best practice)
        sorted_depts = sorted(departments, key=lambda d: d["users"], reverse=True)
        current_address = int(self.supernet.network_address)

        for dept in sorted_depts:
            name = dept["name"]
            vlan_id = dept["vlan_id"]
            users = dept["users"]

            # Calculate prefix length: need users + gateway + network + broadcast
            bits_needed = math.ceil(math.log2(users + 3 + 2))
            prefix = max(32 - bits_needed, self.supernet.prefixlen)

            # Create the subnet
            subnet = ipaddress.ip_network(
                f"{ipaddress.IPv4Address(current_address)}/{prefix}", strict=False
            )

            # Check bounds
            if subnet.broadcast_address > self.supernet.broadcast_address:
                self.errors.append(f"Subnet for '{name}' exceeds supernet")
                continue

            hosts = list(subnet.hosts())
            allocation = {
                "department": name,
                "vlan_id": vlan_id,
                "users": users,
                "subnet": str(subnet),
                "network": str(subnet.network_address),
                "broadcast": str(subnet.broadcast_address),
                "gateway": str(hosts[0]),
                "first_usable": str(hosts[1]),
                "last_usable": str(hosts[-1]),
                "prefix_length": prefix,
                "subnet_mask": str(subnet.netmask),
                "wildcard": str(subnet.hostmask),
                "total_hosts": subnet.num_addresses - 2,
                "available_hosts": subnet.num_addresses - 3,
                "utilization": round((users / (subnet.num_addresses - 3)) * 100, 1),
            }
            self.allocations.append(allocation)

            logger.info(f"  VLAN {vlan_id:>3} {name:<20} -> {str(subnet):<18} "
                        f"({users} users, {allocation['utilization']}%)")

            # Move to next subnet
            current_address = int(subnet.broadcast_address) + 1

        # Check for overlaps
        for i, a1 in enumerate(self.allocations):
            for j, a2 in enumerate(self.allocations):
                if i >= j:
                    continue
                n1 = ipaddress.ip_network(a1["subnet"])
                n2 = ipaddress.ip_network(a2["subnet"])
                if n1.overlaps(n2):
                    self.errors.append(f"Overlap: {a1['department']} <-> {a2['department']}")

        logger.info(f"VLSM done - {len(self.allocations)} subnets allocated")
        return self.allocations

    def get_allocation_by_vlan(self, vlan_id):
        for alloc in self.allocations:
            if alloc["vlan_id"] == vlan_id:
                return alloc
        return None

    def get_summary_table(self):
        """Print a formatted summary table."""
        header = f"{'Department':<20} {'VLAN':>4} {'Subnet':<18} {'Gateway':<15} {'Users':>5} {'Capacity':>8}"
        sep = "-" * len(header)
        rows = [header, sep]
        for a in sorted(self.allocations, key=lambda x: x["vlan_id"]):
            rows.append(f"{a['department']:<20} {a['vlan_id']:>4} {a['subnet']:<18} "
                        f"{a['gateway']:<15} {a['users']:>5} {a['total_hosts']:>8}")
        return "\n".join(rows)

    def has_errors(self):
        return len(self.errors) > 0
