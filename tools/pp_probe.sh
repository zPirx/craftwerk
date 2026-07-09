#!/bin/bash
# pp_probe: read the last N slot selections + eval costs; LRU + big eval = idle-KV loss (upstream), LCP low-sim = byte divergence (our bug class)
grep -a "selected slot\|prompt eval time" ~/.config/craftwerk/logs/llama-server.log | tail -${1:-10}
