#!/bin/bash
# AI Pyramid Ollama Demo auto-start script
# Called from /etc/rc.local

LOG=/tmp/demo_ollama.log

# Reset audio codec
echo 1 > /sys/devices/platform/i2c-10/i2c-0/0-0018/es8311_debug/es8311_reset

# Set DAC volume to 60%
amixer set 'DAC VOLUME' 60% > /dev/null 2>&1

# Wait for tailscaled SOCKS5 proxy (max 60s)
for i in $(seq 1 60); do
    if ss -lntp | grep -q ':1055 '; then
        echo "[startup] tailscaled SOCKS5 proxy ready (${i}s)" >> $LOG
        break
    fi
    sleep 1
done

# Wait for llm-sys to be listening on port 10001 (max 60s)
for i in $(seq 1 60); do
    if ss -lntp | grep -q ':10001 '; then
        echo "[startup] llm-sys ready (${i}s)" >> $LOG
        break
    fi
    sleep 1
done

# Extra settle time for all StackFlow services
sleep 3

# Load environment (Ollama URL etc.) from local config if present
if [ -f /usr/local/m5stack/bin/.env.local ]; then
    set -a
    . /usr/local/m5stack/bin/.env.local
    set +a
fi

exec python3 -u /usr/local/m5stack/bin/AI_Pyramid_Demo_ollama.py >> $LOG 2>&1
