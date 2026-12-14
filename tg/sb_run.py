import sunbeam, runpy  # patch tinygrad's beam_search, then run the matmul test as __main__
runpy.run_path(__import__("os").environ.get("T", "/t.py"), run_name="__main__")
