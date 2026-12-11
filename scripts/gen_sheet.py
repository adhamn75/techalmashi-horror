"""Render one shot of a character sheet (layla/sheet.json) with the same SDXL model/settings as the episode scenes.
Usage: python scripts/gen_sheet.py <shot>   (all seeds of that shot, skipping files that exist)."""
import json, os, sys, time
import torch
from diffusers import StableDiffusionXLPipeline, EulerAncestralDiscreteScheduler

cfg = json.load(open("layla/sheet.json", encoding="utf-8"))
shot = sys.argv[1]
out = cfg["out"] + "/stills"; os.makedirs(out, exist_ok=True)
todo = [s for s in cfg["seeds"] if not os.path.exists(f"{out}/{shot}_{s}.png")]
if not todo:
    print("nothing to render"); sys.exit(0)
torch.set_num_threads(os.cpu_count() or 4)
pipe = StableDiffusionXLPipeline.from_pretrained(cfg["model"], torch_dtype=torch.float32, use_safetensors=True)
pipe.scheduler = EulerAncestralDiscreteScheduler.from_config(pipe.scheduler.config)
pipe.vae.enable_tiling()
for s in todo:
    t = time.time()
    im = pipe(prompt=cfg["style"] + ", " + cfg["shots"][shot], negative_prompt=cfg["neg"], width=768, height=1344,
              num_inference_steps=28, guidance_scale=6, generator=torch.Generator("cpu").manual_seed(s)).images[0]
    im.save(f"{out}/{shot}_{s}.png")
    print(shot, s, f"{time.time() - t:.0f}s", flush=True)
