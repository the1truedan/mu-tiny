# tok/s for SUNBEAM vs BEAM vs plain on tinygrad's own examples/gpt2.py (pinned c7e0307261), Dan 12/13.
# Run as T for sb_run.py (which patches beam_search unless SUNBEAM=0). Greedy (temperature 0), fixed prompt.
# Check: gpt2-medium greedy on the default prompt must start with tinygrad's own expected text (their 10-token check);
# the full text hash is printed so every mode on a card can be compared with its BEAM=0 run.
import sys, io, re, os, statistics, hashlib, runpy

N = os.environ.get("TOK_COUNT", "64")
MODEL = os.environ.get("TOK_MODEL", "gpt2-medium")
EXPECT = "What is the answer to life, the universe, and everything?\n\nThe answer is that we are all one"

class Tee(io.TextIOBase):
  def __init__(self, a): self.a, self.buf = a, io.StringIO()
  def write(self, s): self.a.write(s); self.buf.write(s); return len(s)
  def flush(self): self.a.flush()

tee = Tee(sys.stdout); sys.stdout = tee
sys.argv = ["gpt2.py", "--model_size", MODEL, "--count", N, "--temperature", "0", "--timing", "--seed", "0"]
runpy.run_path(os.environ.get("TOK_GPT2", "/g/gpt2.py"), run_name="__main__")
sys.stdout = tee.a

out = tee.buf.getvalue()
ms = [float(x) for x in re.findall(r"ran model in\s+([\d.]+) ms", out)]
text = out.split("Generating text...\n", 1)[-1].strip() if "Generating text..." in out else ""
decode = ms[4:] if len(ms) > 8 else ms  # skip prefill + first JIT captures
med = statistics.median(decode) if decode else float("nan")
ok = text.startswith(EXPECT) if MODEL == "gpt2-medium" else None
print(f"TOKRESULT model={MODEL} tokens={len(ms)} first_ms={ms[0] if ms else 'nan'} decode_median_ms={med:.2f} "
      f"tok_s={1000/med:.1f} text_ok={ok} text_sha={hashlib.sha256(text.encode()).hexdigest()[:12]}")
