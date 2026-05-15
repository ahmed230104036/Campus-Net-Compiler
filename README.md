# 🖧 Campus Net Compiler

**Automated Campus Network Design, Configuration & Validation System**

> A Python-based system that reads a high-level campus design blueprint (YAML)
> and automatically plans subnets, generates switch/router/firewall configurations,
> maintains a digital twin, and validates the network design.

## 📋 Features

- **Blueprint Parser** — Reads YAML campus design with departments, VLANs, devices, links, and security rules
- **VLSM Subnet Allocator** — Automatically allocates IP subnets using Variable Length Subnet Masking
- **Config Generator** — Produces Cisco IOS configs using Jinja2 templates for:
  - Access Layer Switches (VLANs, STP, Port Security)
  - Distribution/Multilayer Switches (SVIs, Inter-VLAN Routing, OSPF)
  - Edge Router (OSPF, NAT/PAT, ACLs)
  - Router-on-a-Stick (Alternative Design)
  - Linux Firewall (iptables rules)
- **Digital Twin** — NetworkX-based network model with topology visualization
- **Validation Engine** — Automated tests for reachability, isolation, STP, OSPF, and redundancy
- **FastAPI Dashboard** — Web interface with topology view, subnet table, config viewer, and demo controls
- **Design Comparison** — Router-on-a-Stick vs Multilayer Switch analysis

## 🚀 Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Run the Pipeline
```bash
python main.py
```

### 3. Run with Demo Scenario
```bash
python main.py --demo
```

### 4. Launch Dashboard
```bash
python -m uvicorn dashboard.app:app --reload --port 8000
```
Then open: http://localhost:8000

## 📁 Project Structure

```
final_project_routing/
├── blueprint/
│   └── campus.yaml              # Campus design blueprint
├── engine/
│   ├── parser.py                # Blueprint parser + validation
│   ├── vlsm.py                  # VLSM subnet allocator
│   ├── config_generator.py      # Jinja2-based config generator
│   └── validator.py             # Network validation engine
├── twin/
│   └── digital_twin.py          # NetworkX digital twin
├── templates/
│   ├── switch_access.j2         # Access switch template
│   ├── switch_distribution.j2   # L3 switch template
│   ├── router.j2                # Edge router template
│   ├── router_on_a_stick.j2     # ROAS template
│   └── firewall.j2              # Linux iptables template
├── output/
│   ├── configs/                 # Generated configs
│   ├── reports/                 # Validation reports
│   └── topology.png             # Network diagram
├── dashboard/
│   └── app.py                   # FastAPI dashboard
├── main.py                      # Entry point
├── requirements.txt
└── README.md
```

## 🔧 Core Scope

| Feature | Implementation |
|---------|---------------|
| VLANs | Department-based VLAN assignment |
| VLSM/CIDR | Automatic subnet allocation by user count |
| Trunks | Inter-switch trunk links with allowed VLANs |
| SVIs | Layer 3 virtual interfaces on multilayer switches |
| Inter-VLAN Routing | Both Multilayer Switch and Router-on-a-Stick |
| OSPF | Area 0 backbone with default route origination |
| STP | Rapid-PVST with configurable root bridge priority |
| ACLs | Extended ACLs (department-based filtering) |
| DHCP Relay | ip helper-address on SVIs/sub-interfaces |
| NAT/PAT | Pool-based with overload on edge router |
| Linux Firewall | iptables rules with stateful inspection |
| Validation | Automated reachability, isolation & redundancy tests |

## 🎮 Demo Scenario

The system demonstrates adaptability through 3 live changes:

1. **Resize Department** — Increase Engineering from 200 → 350 users (triggers VLSM recalculation)
2. **Add ACL Rule** — Block Library → Server Farm access
3. **Simulate Link Failure** — Core-SW1 ↔ Edge-Router uplink goes down

After each change, the system regenerates configs, updates the digital twin, and re-runs validation to prove the network still works.

## 📊 Tech Stack

- **Python 3.10+** — Core language
- **PyYAML** — Blueprint parsing
- **Jinja2** — Config template engine
- **NetworkX** — Graph-based digital twin
- **Matplotlib** — Topology visualization
- **FastAPI + Uvicorn** — Web dashboard

## 👤 Author

El Sewedy University of Technology — Routing & Switching Course Project
