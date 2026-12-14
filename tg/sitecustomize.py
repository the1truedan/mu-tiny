# mu-tiny 0.2.2: SUNBEAM (spiral kernel search + launch guard) replaces tinygrad's BEAM search whenever BEAM is set.
# SUNBEAM=0 keeps tinygrad's own BEAM. Loaded by Python at start (site), so every script in the image gets it.
import os
if os.environ.get("BEAM", "0") not in ("", "0") and os.environ.get("SUNBEAM", "1") != "0":
  try: import sunbeam  # noqa: F401  (patches tinygrad.codegen.opt.search.beam_search on import)
  except Exception as e: print(f"mu-tiny: SUNBEAM not loaded ({e}); using tinygrad BEAM")
