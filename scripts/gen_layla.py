"""Render دفتر الجارة scenes on GitHub's CPU (free, public repo) with the same model/settings as the old Colab
notebook. Usage: python scripts/gen_layla.py <episode> <part> <parts>  (renders scenes i where (i-1) % parts == part)."""
import json, os, sys, time, traceback
import torch
from diffusers import StableDiffusionXLPipeline, EulerAncestralDiscreteScheduler

ep, part, parts = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
cfg = json.load(open("layla/scenes.json", encoding="utf-8"))
prompts = cfg["episodes"][ep]
out = f"public/layla/ep{ep}"
os.makedirs(out, exist_ok=True)
todo = [i for i in range(1, len(prompts) + 1) if (i - 1) % parts == part and not os.path.exists(f"{out}/scene_{i}.jpg")]
if not todo:
    print("nothing to render"); sys.exit(0)
try:
    torch.set_num_threads(os.cpu_count() or 4)
    pipe = StableDiffusionXLPipeline.from_pretrained(cfg["model"], torch_dtype=torch.float32, use_safetensors=True)
    pipe.scheduler = EulerAncestralDiscreteScheduler.from_config(pipe.scheduler.config)
    pipe.vae.enable_tiling()
    getattr(pipe, "enable_attention_slicing", lambda: None)()
    for i in todo:
        t = time.time()
        g = torch.Generator("cpu").manual_seed(1000 + int(ep) * 10 + i)
        im = pipe(prompt=cfg["style"] + ", " + prompts[i - 1], negative_prompt=cfg["neg"], width=768, height=1344,
                  num_inference_steps=28, guidance_scale=6, generator=g).images[0]
        im.save(f"{out}/scene_{i}.jpg", quality=85)
        print(f"ep{ep} scene {i} in {time.time() - t:.0f}s", flush=True)
except BaseException:
    msg = traceback.format_exc().strip().splitlines()
    print(f"::error::{' | '.join(msg[-4:])[:900]}")
    raise
