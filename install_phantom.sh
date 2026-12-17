#!/data/data/com.termux/files/usr/bin/bash
# PHANTOM SENSE — Install Script
# Run: bash install_phantom.sh
set -e
G='\033[0;32m'; C='\033[0;36m'; Y='\033[1;33m'; NC='\033[0m'
info(){ echo -e "${C}[•]${NC} $1"; }
ok(){   echo -e "${G}[✓]${NC} $1"; }

echo -e "${C}"
cat << 'B'
  ██████╗ ██╗  ██╗ █████╗ ███╗   ██╗████████╗ ██████╗ ███╗   ███╗
  ██╔══██╗██║  ██║██╔══██╗████╗  ██║╚══██╔══╝██╔═══██╗████╗ ████║
  ██████╔╝███████║███████║██╔██╗ ██║   ██║   ██║   ██║██╔████╔██║
  ██╔═══╝ ██╔══██║██╔══██║██║╚██╗██║   ██║   ██║   ██║██║╚██╔╝██║
  ██║     ██║  ██║██║  ██║██║ ╚████║   ██║   ╚██████╔╝██║ ╚═╝ ██║
  ╚═╝     ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝   ╚═╝    ╚═════╝ ╚═╝     ╚═╝
  SENSE  — 5 new senses for your Android phone
B
echo -e "${NC}"

PROJECT="$HOME/phantom"
mkdir -p "$PROJECT"/{core,config,data}
mkdir -p "$PROJECT/nextjs-app"

# ── Python deps ───────────────────────────────────────────────────────────────
info "Installing Python packages..."
pip install -q numpy sounddevice scipy websockets

# ── Node deps ─────────────────────────────────────────────────────────────────
info "Installing Next.js deps..."
[ -f "$PROJECT/nextjs-app/package.json" ] && (
  export NODE_OPTIONS="--max-old-space-size=1024"
  cd "$PROJECT/nextjs-app" && npm install --prefer-offline 2>&1 | tail -3
)

# ── Config ────────────────────────────────────────────────────────────────────
cat > "$PROJECT/config/phantom_config.json" << 'CFG'
{
  "sonar_interval_s": 1.5,
  "ws_port":          8766,
  "data_dir":         "~/phantom/data"
}
CFG

# ── .env ─────────────────────────────────────────────────────────────────────
[ -f "$PROJECT/nextjs-app/.env.local" ] || cat > "$PROJECT/nextjs-app/.env.local" << 'ENV'
NEXT_PUBLIC_PHANTOM_WS=ws://localhost:8766
NEXT_PUBLIC_WS_URL=ws://localhost:8766
ENV

# ── Launchers ─────────────────────────────────────────────────────────────────
cat > "$HOME/phantom.sh" << 'L'
#!/data/data/com.termux/files/usr/bin/bash
export NODE_OPTIONS="--max-old-space-size=1024"
termux-wake-lock
echo "  PHANTOM SENSE"
echo "  Python   : ws://localhost:8766"
echo "  Dashboard: http://localhost:3001"
cd "$HOME/phantom"
python core/phantom_server.py &
PY=$!
cd nextjs-app && npm run dev -- --port 3001
kill $PY 2>/dev/null
L
chmod +x "$HOME/phantom.sh"

ok "Phantom Sense installed"
echo ""
echo "  Start: ~/phantom.sh"
echo "  Open:  http://localhost:3001"
echo ""
echo "  Permissions needed:"
echo "  → Microphone (for sonar)"
echo "  → Location   (for EM Vision WiFi scan)"
echo "  → Bluetooth  (for EM Vision BT scan)"
