#!/data/data/com.termux/files/usr/bin/bash
# ══════════════════════════════════════════════════════════════════
# START EVERYTHING — ECHOAI + GODMODE + PHANTOM SENSE + SENTINEL
# The complete ambient intelligence stack on your Galaxy S7
# ══════════════════════════════════════════════════════════════════
set -e
G='\033[0;32m'; C='\033[0;36m'; Y='\033[1;33m'; P='\033[0;35m'; NC='\033[0m'

export NODE_OPTIONS="--max-old-space-size=1024"

# Load EL key from whichever .env.local exists
EL_KEY=$(grep -h ELEVENLABS_API_KEY ~/echoai/nextjs-app/.env.local ~/godmode/nextjs-app/.env.local 2>/dev/null | head -1 | cut -d= -f2)
export ELEVENLABS_API_KEY="$EL_KEY"

echo -e "${P}"
cat << 'BANNER'
  ███████╗███████╗███╗   ██╗████████╗██╗███╗   ██╗███████╗██╗
  ██╔════╝██╔════╝████╗  ██║╚══██╔══╝██║████╗  ██║██╔════╝██║
  ███████╗█████╗  ██╔██╗ ██║   ██║   ██║██╔██╗ ██║█████╗  ██║
  ╚════██║██╔══╝  ██║╚██╗██║   ██║   ██║██║╚██╗██║██╔══╝  ██║
  ███████║███████╗██║ ╚████║   ██║   ██║██║ ╚████║███████╗███████╗
  ╚══════╝╚══════╝╚═╝  ╚═══╝   ╚═╝   ╚═╝╚═╝  ╚═══╝╚══════╝╚══════╝
  Your phone is alive.
BANNER
echo -e "${NC}"

termux-wake-lock

echo -e "${C}Starting all 4 systems...${NC}"
echo ""

# 1. ECHOAI server (AI backbone, port 6400)
echo -e "${G}[1/5]${NC} ECHOAI server (port 6400)..."
if [ -f "$HOME/echoai/server.js" ]; then
  cd "$HOME/echoai" && node server.js &
  ECHOAI_PID=$!
  echo "      PID $ECHOAI_PID"
else
  echo -e "${Y}      Not found at ~/echoai/server.js — skipping${NC}"
fi
sleep 1

# 2. PHANTOM SENSE (port 8766)
echo -e "${G}[2/5]${NC} PHANTOM SENSE (port 8766)..."
if [ -f "$HOME/phantom/core/phantom_server.py" ]; then
  cd "$HOME/phantom" && python core/phantom_server.py &
  PHANTOM_PID=$!
  echo "      PID $PHANTOM_PID"
else
  echo -e "${Y}      Not found — skipping${NC}"
fi
sleep 1

# 3. GODMODE (port 8765)
echo -e "${G}[3/5]${NC} GODMODE engines (port 8765)..."
if [ -f "$HOME/godmode/core/godmode_server.py" ]; then
  cd "$HOME/godmode" && python core/godmode_server.py &
  GODMODE_PID=$!
  echo "      PID $GODMODE_PID"
else
  echo -e "${Y}      Not found — skipping${NC}"
fi
sleep 1

# 4. SENTINEL brain (port 8767)
echo -e "${G}[4/5]${NC} SENTINEL brain (port 8767)..."
if [ -f "$HOME/sentinel.py" ]; then
  cd "$HOME" && python sentinel.py &
  SENTINEL_PID=$!
  echo "      PID $SENTINEL_PID"
fi
sleep 1

# 5. ECHOAI Next.js dashboard (port 3000)
echo -e "${G}[5/5]${NC} ECHOAI dashboard (port 3000)..."
if [ -d "$HOME/echoai/nextjs-app" ]; then
  cd "$HOME/echoai/nextjs-app" && npm run dev &
  NEXTJS_PID=$!
  echo "      PID $NEXTJS_PID"
fi

echo ""
echo -e "${P}══════════════════════════════════════════${NC}"
echo -e "${P}  SENTINEL STACK RUNNING${NC}"
echo -e "${P}══════════════════════════════════════════${NC}"
echo ""
echo -e "  Dashboard : ${C}http://localhost:3000${NC}"
echo -e "  ECHOAI API: ws://localhost:6400"
echo -e "  Phantom   : ws://localhost:8766"
echo -e "  GODMODE   : ws://localhost:8765"
echo -e "  Sentinel  : ws://localhost:8767"
echo ""
echo -e "  Open Chrome → ${C}http://localhost:3000${NC}"
echo -e "  Tap the ${Y}👁 Sense${NC} tab to see all 5 senses"
echo ""

# Keep alive — wait for any process to die
wait $ECHOAI_PID $PHANTOM_PID $GODMODE_PID $SENTINEL_PID $NEXTJS_PID 2>/dev/null

echo -e "${Y}A process exited. Shutting down all...${NC}"
kill $ECHOAI_PID $PHANTOM_PID $GODMODE_PID $SENTINEL_PID $NEXTJS_PID 2>/dev/null
#!/bin/bash

echo "🧠 Starting SENTINEL STACK..."

# Kill old processes (avoid port conflicts)
killall node 2>/dev/null
killall python 2>/dev/null

# Start Phantom server
echo "🔵 Starting Phantom Server..."
cd ~
nohup python phantom_server.py > phantom.log 2>&1 &

# Start Sentinel brain
echo "🟣 Starting Sentinel..."
nohup python sentinel.py > sentinel.log 2>&1 &

# Start ECHOAI backend
echo "🟢 Starting ECHOAI..."
cd ~/echoai
nohup node server.js > echoai.log 2>&1 &

# Start GODMODE dashboard
echo "🟡 Starting GODMODE..."
cd ~/echoctl
nohup npm run dev > godmode.log 2>&1 &

# Start Phantom dashboard
echo "🟠 Starting Phantom Dashboard..."
cd ~/phantom-dashboard
nohup npm run dev -- -p 3001 > phantom-ui.log 2>&1 &

echo ""
echo "🚀 ALL SYSTEMS RUNNING"
echo "ECHOAI   → http://localhost:6400"
echo "GODMODE  → http://localhost:3000"
echo "PHANTOM  → http://localhost:3001"
