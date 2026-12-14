"""Deterministic bounded liquid morphology and source-UV transport plans."""
import hashlib
import math
import random

from .policy import normalize_sheet_material, wet_state
from .transport import trace_liquid_path


def material_seed(seed, component):
    return int.from_bytes(hashlib.sha256(f"surface-liquid-material-v1:{seed}:{component}".encode()).digest()[:8], "big")


def plan_sheet_liquids(policy, surface, seed, *, runoff_path=None):
    policy = normalize_sheet_material(policy)
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("SHEET_MATERIAL_SEED")
    plans = []
    if runoff_path is not None and (len(policy['liquids']) != 1 or
            policy['liquids'][0]['effect'] not in ('coffee_spill', 'poured_trail')):
        raise ValueError('LIQUID_RUNOFF_PLAN_SCOPE')
    aspect = surface.height_mm / surface.width_mm
    for index, row in enumerate(policy["liquids"]):
        identity = row.get("seed", material_seed(seed, f"liquid:{index}:{row['effect']}"))
        rng = random.Random(identity)
        radius = math.sqrt(row["coverage"] * aspect / math.pi)
        effect = row["effect"]
        blobs = [[0., 0., .78, 1., 0.]]
        if effect == "coffee_spill":
            for n in range(7):
                angle = 2 * math.pi * n / 7 + rng.uniform(-.3, .3)
                distance = rng.uniform(.38, .64)
                blobs.append([distance * math.cos(angle), distance * math.sin(angle),
                    rng.uniform(.39, .60), rng.uniform(.85, 1.2), rng.uniform(-math.pi, math.pi)])
        elif effect == "water_tide":
            blobs = [[-.25, -.12, .86, .57, -.3], [.20, .15, .88, .65, .2], [.47, .12, .42, .8, .1]]
        elif effect == "liquid_splash":
            blobs = [[0., 0., .6, .9, 0.]]
            for n in range(6):
                angle = 2 * math.pi * n / 6 + rng.uniform(-.2, .2)
                blobs.append([.38 * math.cos(angle), .38 * math.sin(angle), .32, .4, angle])
            for _ in range(15):
                angle, distance = rng.uniform(-math.pi, math.pi), rng.uniform(.95, 1.7)
                blobs.append([distance * math.cos(angle), distance * math.sin(angle), rng.uniform(.027, .12),
                    rng.uniform(.7, 1.3), angle])
        flow = None
        if runoff_path is not None or effect in {"poured_trail", "edge_spill"} or (policy["history"] == "spilled_on_curved_surface"
                and effect in {"coffee_spill", "water_tide"}):
            length = row["flow_length"] if runoff_path is not None or effect in {"poured_trail", "edge_spill"} else row["flow_length"] * .55
            flow = trace_liquid_path(surface, row["center_uv"], row["direction_uv"], length,
                history=policy["history"], gravity_world=policy["gravity_world"],
                heading_plan=runoff_path)
            if effect == "edge_spill" and not flow["edge_reached"]:
                raise ValueError("SHEET_MATERIAL_EDGE_SPILL_DOES_NOT_REACH_EDGE")
        plans.append({**row, "instance_index": index, "seed": identity, "wet_state": wet_state(row["moisture"]),
            "radius_page_width": radius, "page_aspect": aspect, "blobs": blobs,
            "rim_width_page_width": max(.0011, radius * .012),
            "ring_angle": rng.uniform(-math.pi, math.pi), "ring_gap": rng.uniform(.22, .9),
            "ring_aspect": rng.uniform(.88, 1.08), "flow": flow})
    return plans
