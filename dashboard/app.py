"""
FastAPI Dashboard - web interface for the Campus Net Compiler.
Shows topology, subnets, configs, validation, and demo controls.
"""
import os, sys, json, logging, shutil
from fastapi import FastAPI, UploadFile, File
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from engine.parser import BlueprintParser
from engine.vlsm import VLSMAllocator
from engine.config_generator import ConfigGenerator
from engine.validator import NetworkValidator
from twin.digital_twin import DigitalTwin

BLUEPRINT = os.path.join(BASE_DIR, "blueprint", "campus.yaml")
TEMPLATES = os.path.join(BASE_DIR, "templates")
OUTPUT = os.path.join(BASE_DIR, "output")
CONFIGS = os.path.join(OUTPUT, "configs")
REPORTS = os.path.join(OUTPUT, "reports")

for d in [CONFIGS, REPORTS, OUTPUT]:
    os.makedirs(d, exist_ok=True)


current_blueprint = BLUEPRINT

def build_pipeline(bp_path=None):
    global current_blueprint
    if bp_path:
        current_blueprint = bp_path
    parser = BlueprintParser(current_blueprint)
    bp = parser.parse()
    vlsm = VLSMAllocator(bp["campus"]["supernet"])
    allocs = vlsm.allocate(bp["departments"])
    gen = ConfigGenerator(TEMPLATES, CONFIGS)
    files = gen.generate_all(bp, allocs)
    twin = DigitalTwin()
    twin.build_from_blueprint(bp, allocs)
    topo = os.path.join(OUTPUT, "topology.png")
    twin.draw_topology(topo)
    val = NetworkValidator(twin)
    report = val.run_all_tests()
    return {"blueprint": bp, "allocations": allocs, "vlsm": vlsm,
            "files": files, "twin": twin, "report": report,
            "validator": val, "topo": topo, "parser": parser}


pipeline = build_pipeline()
app = FastAPI(title="Campus Net Compiler")


def render_dashboard():
    bp = pipeline["blueprint"]
    campus = bp["campus"]
    allocs = pipeline["allocations"]
    report = pipeline["report"]
    files = pipeline["files"]
    state = pipeline["twin"].get_state()
    summary = report["summary"]

    # Subnet table rows
    subnet_rows = ""
    for a in sorted(allocs, key=lambda x: x["vlan_id"]):
        subnet_rows += f"""<tr>
            <td>{a['vlan_id']}</td><td>{a['department']}</td>
            <td><code>{a['subnet']}</code></td><td><code>{a['gateway']}</code></td>
            <td>{a['users']}</td><td>{a['total_hosts']}</td></tr>"""

    # Test result rows
    test_rows = ""
    for t in report["tests"]:
        cls = "pass" if t["passed"] else "fail"
        test_rows += f"""<tr class="{cls}">
            <td>{'PASS' if t['passed'] else 'FAIL'}</td>
            <td>{t['category']}</td><td>{t['name']}</td>
            <td><span class="badge-{cls}">{t['status']}</span></td></tr>"""

    # Config links
    config_links = "".join(f'<a href="/api/config/{f}" class="cfg-link" target="_blank">{f}</a>\n' for f in files)

    # Device cards
    dev_cards = ""
    type_colors = {"Router":"#E74C3C","Multilayer Switch":"#3498DB",
                   "Access Switch":"#2ECC71","Linux Firewall":"#F39C12"}
    for name, info in state["devices"].items():
        dtype = info["type"].replace("_"," ").title()
        color = type_colors.get(dtype, "#95A5A6")
        nbrs = ", ".join(info["neighbors"]) or "None"
        dev_cards += f"""<div class="dev-card">
            <div class="dev-icon" style="background:{color}">{name[:2]}</div>
            <div><h4>{name}</h4><small>{dtype} | {info['layer'].title()}</small>
            <br><small style="color:#888">Neighbors: {nbrs}</small></div></div>"""

    # Packet Tracer device mapping
    pt_models = {"multilayer_switch": "3560-24PS", "access_switch": "2960-24TT",
                 "router": "2911", "linux_firewall": "Server-PT"}

    pt_devices = ""
    for dev in bp.get("devices", []):
        model = pt_models.get(dev["type"], "Generic")
        pt_devices += f"""<tr>
            <td>{dev['name']}</td><td>{dev['type'].replace('_',' ').title()}</td>
            <td><code>{model}</code></td><td>{dev['layer'].title()}</td></tr>"""

    # Wiring table (port-to-port)
    pt_port_counter = {}  # track which port each device is on
    wiring_rows = ""
    for link in bp.get("links", []):
        dev_a = link["from"]
        dev_b = link["to"]
        type_a = next((d["type"] for d in bp["devices"] if d["name"]==dev_a), "")
        type_b = next((d["type"] for d in bp["devices"] if d["name"]==dev_b), "")

        # Assign port numbers
        pt_port_counter[dev_a] = pt_port_counter.get(dev_a, 0) + 1
        pt_port_counter[dev_b] = pt_port_counter.get(dev_b, 0) + 1
        pa = pt_port_counter[dev_a]
        pb = pt_port_counter[dev_b]

        port_a = f"Gig0/{pa}" if type_a in ("multilayer_switch","router") else f"Fa0/{pa}"
        port_b = f"Gig0/{pb}" if type_b in ("multilayer_switch","router") else f"Fa0/{pb}"
        if type_a == "linux_firewall": port_a = f"Fa0"
        if type_b == "linux_firewall": port_b = f"Fa0"

        cable = "Copper Cross-Over" if link.get("type")=="trunk" else "Copper Straight-Through"
        vlans = str(link.get('allowed_vlans','')) if link.get('allowed_vlans') else '-'

        wiring_rows += f"""<tr>
            <td>{dev_a}</td><td><code>{port_a}</code></td>
            <td>{dev_b}</td><td><code>{port_b}</code></td>
            <td>{link.get('type','')}</td><td>{vlans}</td>
            <td>{cable}</td></tr>"""

    # Config steps for each device
    config_steps = ""
    for dev in bp.get("devices", []):
        cfg_file = f"{dev['name']}.cfg" if dev['type'] != 'linux_firewall' else f"{dev['name']}.sh"
        if cfg_file in files:
            config_steps += f"""<tr>
                <td>{dev['name']}</td><td><code>{cfg_file}</code></td>
                <td>CLI &gt; enable &gt; conf t &gt; paste config</td>
                <td><a href='/api/config/{cfg_file}' target='_blank' class='cfg-link' style='margin:0'>Open</a></td></tr>"""

    return f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Campus Net Compiler</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',sans-serif;background:#0a0a1a;color:#e0e0e0}}
nav{{background:linear-gradient(135deg,#0f0c29,#302b63);padding:1rem 2rem;display:flex;
    justify-content:space-between;align-items:center;border-bottom:1px solid #333}}
nav h1{{font-size:1.3rem;color:#00d2ff}}
nav span{{color:#aaa;font-size:.85rem}}
.wrap{{max-width:1400px;margin:0 auto;padding:1.5rem}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:1rem;margin-bottom:1.5rem}}
.stat{{background:linear-gradient(135deg,#16213e,#0f3460);border-radius:14px;padding:1.2rem;
       border:1px solid #1a1a3e;transition:transform .3s}}
.stat:hover{{transform:translateY(-3px)}}
.stat .lbl{{font-size:.75rem;color:#888;text-transform:uppercase;letter-spacing:1px}}
.stat .val{{font-size:1.8rem;font-weight:700;color:#00d2ff;margin-top:.3rem}}
.tabs{{display:flex;gap:.4rem;margin-bottom:1.2rem;flex-wrap:wrap}}
.tab{{padding:.5rem 1rem;border-radius:8px;cursor:pointer;background:#1a1a3e;
     color:#aaa;border:1px solid #2a2a4e;font-size:.85rem;transition:.3s}}
.tab:hover{{background:#2a2a4e;color:#fff}}
.tab.active{{background:linear-gradient(135deg,#00d2ff,#7b2ff7);color:#fff;border-color:transparent}}
.tc{{display:none}}.tc.active{{display:block}}
.section{{background:#111125;border-radius:14px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #1a1a3e}}
.section h2{{font-size:1.2rem;margin-bottom:1rem}}
table{{width:100%;border-collapse:collapse;font-size:.85rem}}
th{{background:#1a1a3e;padding:.6rem;text-align:left;color:#00d2ff;border-bottom:2px solid #333}}
td{{padding:.5rem .6rem;border-bottom:1px solid #1a1a2e}}
tr:hover{{background:#1a1a3e}}
code{{background:#0a0a2e;padding:2px 5px;border-radius:4px;color:#00d2ff;font-size:.8rem}}
.badge-pass{{padding:2px 8px;border-radius:10px;font-size:.7rem;background:#0d3320;color:#2ecc71}}
.badge-fail{{padding:2px 8px;border-radius:10px;font-size:.7rem;background:#3d1515;color:#e74c3c}}
tr.fail{{background:#1a0a0a}}
.topo-img{{width:100%;border-radius:10px;border:1px solid #333}}
.cfg-link{{display:inline-block;padding:.4rem .8rem;margin:.2rem;border-radius:6px;
          background:#1a1a3e;color:#00d2ff;text-decoration:none;font-size:.85rem;border:1px solid #2a2a4e}}
.cfg-link:hover{{background:#2a2a4e}}
.dev-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:.8rem}}
.dev-card{{background:#16213e;border-radius:10px;padding:.8rem;display:flex;gap:.8rem;
          align-items:center;border:1px solid #2a2a4e}}
.dev-icon{{width:42px;height:42px;border-radius:10px;display:flex;align-items:center;
          justify-content:center;color:#fff;font-weight:700;font-size:.8rem;flex-shrink:0}}
.dev-card h4{{color:#fff;font-size:.9rem}}
.demo-btn{{padding:.6rem 1.2rem;border-radius:8px;border:none;cursor:pointer;
          font-size:.85rem;font-weight:600;color:#fff;margin:.3rem;transition:.3s}}
.demo-btn:hover{{transform:translateY(-2px)}}
.btn-blue{{background:linear-gradient(135deg,#00d2ff,#7b2ff7)}}
.btn-red{{background:linear-gradient(135deg,#e74c3c,#c0392b)}}
.btn-green{{background:linear-gradient(135deg,#2ecc71,#27ae60)}}
#demo-out{{background:#0a0a1a;border-radius:8px;padding:1rem;margin-top:.8rem;
          font-family:monospace;font-size:.8rem;white-space:pre-wrap;
          max-height:350px;overflow-y:auto;border:1px solid #333;display:none}}
.cmp table{{font-size:.85rem}}
.upload-bar{{background:#16213e;border-radius:10px;padding:.8rem 1.2rem;margin-bottom:1.2rem;
            display:flex;align-items:center;gap:1rem;border:1px solid #2a2a4e;flex-wrap:wrap}}
.upload-bar label{{color:#aaa;font-size:.85rem}}
.upload-bar input[type=file]{{color:#aaa;font-size:.8rem}}
.upload-btn{{padding:.4rem 1rem;border-radius:6px;border:none;cursor:pointer;font-size:.85rem;
            font-weight:600;color:#fff;background:linear-gradient(135deg,#00d2ff,#7b2ff7);transition:.3s}}
.upload-btn:hover{{transform:translateY(-2px)}}
#upload-status{{color:#2ecc71;font-size:.8rem}}
</style></head>
<body>
<nav><h1>Campus Net Compiler</h1><span>{campus['name']} - {campus['supernet']}</span></nav>
<div class="wrap">
<div class="upload-bar">
  <label>Upload Blueprint:</label>
  <input type="file" id="yaml-file" accept=".yaml,.yml">
  <button class="upload-btn" onclick="uploadYAML()">Upload & Rebuild</button>
  <span id="upload-status"></span>
  <span style="color:#666;font-size:.75rem;margin-left:auto">Current: {os.path.basename(current_blueprint)}</span>
</div>
<div class="stats">
  <div class="stat"><div class="lbl">Departments</div><div class="val">{len(bp['departments'])}</div></div>
  <div class="stat"><div class="lbl">Devices</div><div class="val">{len(bp['devices'])}</div></div>
  <div class="stat"><div class="lbl">Configs</div><div class="val">{len(files)}</div></div>
  <div class="stat"><div class="lbl">Validation</div><div class="val">{summary['passed']}/{summary['total']}</div></div>
</div>
<div class="tabs">
  <div class="tab active" onclick="showTab('topology')">Topology</div>
  <div class="tab" onclick="showTab('subnets')">Subnets</div>
  <div class="tab" onclick="showTab('devices')">Devices</div>
  <div class="tab" onclick="showTab('configs')">Configs</div>
  <div class="tab" onclick="showTab('validation')">Validation</div>
  <div class="tab" onclick="showTab('comparison')">Comparison</div>
  <div class="tab" onclick="showTab('pt')">Packet Tracer</div>
  <div class="tab" onclick="showTab('demo')">Demo</div>
</div>
<div id="topology" class="tc active"><div class="section"><h2>Network Topology</h2>
  <img src="/api/topology" alt="Topology" class="topo-img" id="topo-img"></div></div>
<div id="subnets" class="tc"><div class="section"><h2>VLSM Subnet Allocation</h2>
  <table><thead><tr><th>VLAN</th><th>Department</th><th>Subnet</th><th>Gateway</th>
  <th>Users</th><th>Capacity</th></tr></thead>
  <tbody>{subnet_rows}</tbody></table></div></div>
<div id="devices" class="tc"><div class="section"><h2>Network Devices</h2>
  <div class="dev-grid">{dev_cards}</div></div></div>
<div id="configs" class="tc"><div class="section"><h2>Generated Configs</h2>
  <p style="color:#888;margin-bottom:.8rem">Click to view each config file:</p>
  {config_links}</div></div>
<div id="validation" class="tc"><div class="section"><h2>Validation Results</h2>
  <div style="text-align:center;margin-bottom:1rem">
    <div style="font-size:2.5rem;font-weight:700;color:{'#2ecc71' if summary['passed']==summary['total'] else '#f39c12'}">{summary['pass_rate']}</div>
    <div style="color:#888">{summary['passed']} passed / {summary['failed']} failed</div></div>
  <table><thead><tr><th></th><th>Category</th><th>Test</th><th>Status</th></tr></thead>
  <tbody>{test_rows}</tbody></table></div></div>
<div id="comparison" class="tc"><div class="section cmp"><h2>Router-on-a-Stick vs Multilayer Switch</h2>
  <table><thead><tr><th>Feature</th><th>Router-on-a-Stick</th><th>Multilayer Switch</th></tr></thead>
  <tbody>
    <tr><td>Method</td><td>Sub-interfaces (dot1Q)</td><td>SVIs</td></tr>
    <tr><td>Performance</td><td>Lower (single link)</td><td>Higher (hardware)</td></tr>
    <tr><td>Scalability</td><td>Limited</td><td>Better</td></tr>
    <tr><td>Cost</td><td>Lower</td><td>Higher</td></tr>
    <tr><td>Redundancy</td><td>Single point of failure</td><td>Multiple uplinks</td></tr>
    <tr><td>Best For</td><td>Small networks</td><td>Medium-Large campus</td></tr>
  </tbody></table></div></div>
<div id="pt" class="tc">
<div class="section"><h2>Step 1: Devices to Add</h2>
  <p style="color:#888;margin-bottom:.8rem">Drag these devices into Packet Tracer:</p>
  <table><thead><tr><th>Device Name</th><th>Type</th><th>PT Model</th><th>Layer</th></tr></thead>
  <tbody>{pt_devices}</tbody></table></div>
<div class="section"><h2>Step 2: Wiring (Cables)</h2>
  <p style="color:#888;margin-bottom:.8rem">Connect these ports using the correct cable type:</p>
  <table><thead><tr><th>Device A</th><th>Port A</th><th>Device B</th><th>Port B</th><th>Type</th><th>VLANs</th><th>Cable</th></tr></thead>
  <tbody>{wiring_rows}</tbody></table></div>
<div class="section"><h2>Step 3: Apply Configs</h2>
  <p style="color:#888;margin-bottom:.8rem">Click each device in PT, go to CLI, type <code>enable</code> then <code>conf t</code>, and paste:</p>
  <table><thead><tr><th>Device</th><th>Config File</th><th>How to Apply</th><th>View</th></tr></thead>
  <tbody>{config_steps}</tbody></table></div>
<div class="section"><h2>Step 4: Verify</h2>
  <p style="color:#888;margin-bottom:.8rem">After pasting all configs, test in PT CLI:</p>
  <table><thead><tr><th>Test</th><th>Command</th><th>Expected</th></tr></thead>
  <tbody>
    <tr><td>Check VLANs</td><td><code>show vlan brief</code></td><td>VLANs 10,20,30,40,50,99 visible</td></tr>
    <tr><td>Check Trunks</td><td><code>show interfaces trunk</code></td><td>Trunk ports with allowed VLANs</td></tr>
    <tr><td>Check SVIs</td><td><code>show ip interface brief</code></td><td>VLAN interfaces up/up</td></tr>
    <tr><td>Check OSPF</td><td><code>show ip ospf neighbor</code></td><td>Neighbors in FULL state</td></tr>
    <tr><td>Check Routes</td><td><code>show ip route</code></td><td>Routes for all subnets</td></tr>
    <tr><td>Check ACLs</td><td><code>show access-lists</code></td><td>ACL rules applied</td></tr>
    <tr><td>Ping Test</td><td><code>ping 10.0.3.1</code></td><td>Reply from gateway</td></tr>
  </tbody></table></div>
</div>
<div id="demo" class="tc"><div class="section"><h2>Demo Scenario</h2>
  <p style="color:#888;margin-bottom:.8rem">Test system response to live changes:</p>
  <button class="demo-btn btn-blue" onclick="runDemo('resize')">Resize Dept</button>
  <button class="demo-btn btn-red" onclick="runDemo('failure')">Link Failure</button>
  <button class="demo-btn btn-green" onclick="runDemo('acl')">Add ACL</button>
  <button class="demo-btn btn-blue" onclick="runDemo('full')">Full Demo</button>
  <div id="demo-out"></div></div></div>
</div>
<script>
function showTab(id){{
  document.querySelectorAll('.tc').forEach(t=>t.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));
  document.getElementById(id).classList.add('active');
  event.target.classList.add('active');
}}
async function runDemo(type){{
  const out=document.getElementById('demo-out');
  out.style.display='block';out.textContent='Running...\\n';
  try{{
    const res=await fetch('/api/demo/'+type,{{method:'POST'}});
    out.textContent=JSON.stringify(await res.json(),null,2);
    document.getElementById('topo-img').src='/api/topology?'+Date.now();
  }}catch(e){{out.textContent='Error: '+e.message}}
}}
async function uploadYAML(){{
  const file=document.getElementById('yaml-file').files[0];
  const status=document.getElementById('upload-status');
  if(!file){{status.textContent='Pick a file first';status.style.color='#e74c3c';return}}
  status.textContent='Uploading...';status.style.color='#f39c12';
  const fd=new FormData();fd.append('file',file);
  try{{
    const res=await fetch('/api/upload',{{method:'POST',body:fd}});
    const data=await res.json();
    if(data.status==='ok'){{
      if(data.warnings && data.warnings.length > 0){{
        alert("File loaded with missing parts (Defaults used):\\n- " + data.warnings.join("\\n- "));
      }}
      status.textContent='Rebuilt! Refreshing...';status.style.color='#2ecc71';
      setTimeout(()=>location.reload(),500);
    }}
    else{{status.textContent='Error: '+data.error;status.style.color='#e74c3c'}}
  }}catch(e){{status.textContent='Error: '+e.message;status.style.color='#e74c3c'}}
}}
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return render_dashboard()

@app.get("/api/topology")
async def topology():
    p = pipeline.get("topo", "")
    return FileResponse(p, media_type="image/png") if os.path.exists(p) else JSONResponse({"error":"not found"}, 404)

@app.get("/api/config/{filename}")
async def config(filename: str):
    p = os.path.join(CONFIGS, filename)
    if os.path.exists(p):
        with open(p) as f:
            return HTMLResponse(f"<pre style='background:#0a0a1a;color:#00d2ff;padding:2rem'>{f.read()}</pre>")
    return JSONResponse({"error":"not found"}, 404)

@app.get("/api/state")
async def state():
    return pipeline["twin"].get_state()

@app.post("/api/demo/{demo_type}")
async def demo(demo_type: str):
    global pipeline
    bp = pipeline["blueprint"]
    twin = pipeline["twin"]

    if demo_type == "resize":
        for d in bp["departments"]:
            if d["name"]=="Engineering":
                old=d["users"]; d["users"]=350
        pipeline = build_pipeline()
        return {"action":"resize","old":old,"new":350,"status":"ok"}

    elif demo_type == "failure":
        r = twin.simulate_link_failure("Core-SW1","Edge-Router")
        twin.draw_topology(pipeline["topo"],"After Link Failure")
        v = NetworkValidator(twin)
        pipeline["report"] = v.run_all_tests()
        return {"action":"failure","result":r,"validation":pipeline["report"]["summary"]}

    elif demo_type == "acl":
        rule = {"action":"deny","protocol":"ip","source":"Library","destination":"Server Farm"}
        for acl in bp.get("acls",[]):
            if acl["name"]=="ALLOW_ADMIN_ONLY":
                acl["rules"].insert(0,rule); break
        pipeline = build_pipeline()
        return {"action":"acl","check":pipeline["twin"].check_acl_allows("Library","Server Farm")}

    elif demo_type == "full":
        for d in bp["departments"]:
            if d["name"]=="Engineering": d["users"]=350
        rule={"action":"deny","protocol":"ip","source":"Library","destination":"Server Farm"}
        for acl in bp.get("acls",[]):
            if acl["name"]=="ALLOW_ADMIN_ONLY":
                if rule not in acl["rules"]: acl["rules"].insert(0,rule); break
        pipeline = build_pipeline()
        f = pipeline["twin"].simulate_link_failure("Core-SW1","Edge-Router")
        pipeline["twin"].draw_topology(pipeline["topo"],"After Full Demo")
        v = NetworkValidator(pipeline["twin"])
        pipeline["report"] = v.run_all_tests()
        return {"action":"full_demo","failure":f,"validation":pipeline["report"]["summary"]}

    return {"error":"unknown demo type"}

@app.post("/api/upload")
async def upload_yaml(file: UploadFile = File(...)):
    global pipeline, current_blueprint
    try:
        dest = os.path.join(BASE_DIR, "blueprint", "custom_uploaded.yaml")
        content = await file.read()
        with open(dest, "wb") as f:
            f.write(content)
            
        # Test parser first to not break current pipeline
        parser = BlueprintParser(dest)
        bp = parser.parse() # This will raise ValueError if invalid
        
        # Rebuild pipeline with the new file
        pipeline = build_pipeline(dest)
        
        # Get warnings from parser if any
        warnings = pipeline["parser"].errors
        
        return {"status": "ok", "file": file.filename,
                "warnings": warnings,
                "departments": len(pipeline["blueprint"]["departments"]),
                "devices": len(pipeline["blueprint"]["devices"])}
    except Exception as e:
        return JSONResponse({"status": "error", "error": str(e)}, 400)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
