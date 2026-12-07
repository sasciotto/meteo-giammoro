"""Regression checks for radar and centroid timestamp matching."""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_time_matching_rejects_nonconcurrent_radar_centroids():
    if shutil.which("node") is None:
        pytest.skip("Node.js is not available")
    node_script = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
let code = fs.readFileSync('trajectory_map_ui.js', 'utf8');
const needle = '  function updateCaption(){';
assert(code.includes(needle));
code = code.replace(needle, '  window.__matchTest={compatibleTime,radarMatch,setFrame:f=>{manifest={frames:[f]};frameIndex=0;}};' + '\n' + needle);
const context = {window:{},document:{addEventListener:()=>{}},console,
  setTimeout,clearTimeout,setInterval,clearInterval,Date,Intl};
vm.createContext(context);
vm.runInContext(code,context);
const h = context.window.__matchTest;
const t = '2026-12-07T10:00:00Z';
const point = timestamp => ({lat:38.2,lon:15.3,timestamp});
const model = {demo:false,p:point(t),tr:{timestamp:t},
  history:[point('2026-12-07T09:45:00Z'),point('2026-12-07T09:58:00Z')]};
assert(h.compatibleTime(t,'2026-12-07T10:04:00Z'));
assert(!h.compatibleTime(t,'2026-12-07T10:04:01Z'));
assert(!h.compatibleTime(null,t));
h.setFrame({time:'2026-12-07T10:02:00Z'});
assert.strictEqual(h.radarMatch(model).status,'current');
h.setFrame({time:'2026-12-07T09:46:00Z'});
assert.strictEqual(h.radarMatch(model).status,'history');
h.setFrame({time:'2026-12-07T09:20:00Z'});
assert.strictEqual(h.radarMatch(model).status,'mismatch');
assert.strictEqual(h.radarMatch({...model,demo:true}).status,'demo');
console.log('timestamp checks OK');
"""
    result = subprocess.run(
        ["node", "-e", node_script],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "timestamp checks OK" in result.stdout


def test_mismatched_frames_never_project_a_track():
    script = Path("trajectory_map_ui.js").read_text(encoding="utf-8")
    assert "if(radarMismatch)history=[];" in script
    assert "match.status==='current'" in script
    assert "!manualHistory" in script
    assert "m.validated" in script
