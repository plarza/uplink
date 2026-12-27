#!/usr/bin/env python3
"""Exercise the match slot and offscreen renderer without a server or app launch."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
from fun_cache import seed
MAIN = """
namespace uplink
pub fn main() -> u8 {
    provide { std.sys.Host, std.tasks.PoolTasks, mac.Sys, gamerender.Metal, gamerender.Timing } {
        let pool = mac.Sys.pool_push()
        defer mac.Sys.pool_pop(pool)
        let scene = MatchSlot { conn: 1, map: 13, you: 1, dir: std.sys.Env.var("TEST_MAP") ?? "",
            active: true, local: wire.GamePlayer { weapon: 2 },
            others: [gamerender.Pose { x: 128.0, y: 0.0, z: 0.0, yaw: 180.0, pitch: 0.0 }] }
        let .Ok(slot) = std.hot.try_box_new_shared<MatchSlot>(move scene) else { return 1 }
        mac.Sys.keep(mac.Sys.c_object(), MATCH_SLOT, slot, 0)
        let size = gamerender.trial_size()
        scope {
            let worker = fork { gamerender.benchmark(size, true) }
            std.sys.Clock.sleep(std.time.millis(4096))
            mac.Sys.keep(mac.Sys.c_object(), MATCH_SLOT, 0, 0)
            worker.join_ok()
        }
        let _ = std.hot.try_box_take<MatchSlot>(slot)
        0
    }
}
"""

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    MAP = seed(work) / "Games/13"
    for folder in ("client", "server", "wire"):
        shutil.copytree(ROOT / folder, work / folder)
    shutil.copy(ROOT / "workspace.blood", work)
    (work / "client/main.blood").write_text(MAIN)
    subprocess.run([Path.home() / ".blood/bin/blood", "build", "uplink.main", "-o", "bench"],
                   cwd=work, check=True)
    result = subprocess.run([work / "bench"], cwd=work, env=dict(os.environ, UPLINK_BENCH_RENDER="1", TEST_MAP=str(MAP)),
                            stderr=subprocess.PIPE, text=True, timeout=16, check=True)
    print(result.stderr, end="")
    if not re.search(r"render: [1-9]\d* completed, .* [1-9]\d* us GPU/frame", result.stderr):
        raise SystemExit("No completed Metal frames with GPU timing")
