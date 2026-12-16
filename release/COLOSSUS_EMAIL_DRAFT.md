<!-- Draft, not sent. Fill the [brackets] after v0.2 ships. Numbers marked (12/10) are from the Inspiron runs that night. -->

**To:** [xAI contact / Colossus site address]
**Subject:** mu-tiny v0.2: old laptops doing real AI work on open drivers (USB drop-off?)

Good morning,

My name is Dan Adams. I build mu-tiny, a free, open-source Linux that boots off a USB stick and turns old laptops and spare GPUs into compute nodes using only open drivers. Version 0.2 is out ([release link]), and since the Colossus building is in my town, I would like to drop off a USB drive or show it to your team in person.

What it does today, measured on my own hardware:

- **2014 Dell Inspiron (AMD A8, Radeon R5):** 98 GFLOPS of GPU math, H.264 encoding on the GPU faster than real time (37.5 fps at 1080p), and a 1.2B LLM writing 10.4 tok/s on the GPU through Vulkan, about 1.8x its CPU speed (12/10).
- **2010 Dell Latitude E6410:** no Vulkan or OpenCL driver exists for its graphics. It still does 18 GFLOPS of GPU math through plain OpenGL ES 2.
- **RTX 4060 Ti with NO NVIDIA driver:** 2,094 to 2,293 GFLOPS (tinygrad).
- **$40 Chromebook:** Crysis at 34 to 46 fps.
- **Every box writes its own compute report** (what its chips can run, what it measured), and one command gathers the whole fleet into a table so jobs go to the box that can do them.
- [DVD to H.264 all-GPU / Real-ESRGAN / IREE numbers from 12/10, if they hold up]

It runs from the stick and does not install to the laptop's disk.

Two ways I can show it:

1. 20 minutes on a laptop at your site, booting cold and running the tests live.
2. A USB drive with v0.2 and the benchmark notes, for your team to boot on whatever hardware is lying around.

Happy to go with whatever fits your security rules (I know a mailed USB stick is not everyone's favorite thing). The release link and checksums work just as well.

Thank you,
Dan

[phone / email / GitHub]

I am DAN THE MAN ADAMS! - you've been email'd.
