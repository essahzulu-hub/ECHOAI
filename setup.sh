#!/data/data/com.termux/files/usr/bin/bash
# =============================================================================
# ECHOCTL v2 — Setup Script
# Installs Python backend + Node.js / Next.js frontend on Galaxy S7 (Termux)
# Run once: bash setup.sh
# =============================================================================
set -e
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'
info()    { echo -e "${CYAN}[•]${NC} $1"; }
ok()      { echo -e "${GREEN}[✓]${NC} $1"; }
warn()    { echo -e "${YELLOW}[!]${NC} $1"; }
err()     { echo -e "${RED}[✗]${NC} $1"; exit 1; }

echo -e "${CYAN}"
cat << 'BANNER'
  ███████╗ ██████╗██╗  ██╗ ██████╗  ██████╗████████╗██╗     ██╗   ██╗██████╗
  ██╔════╝██╔════╝██║  ██║██╔═══██╗██╔════╝╚══██╔══╝██║     ██║   ██║╚════██╗
  █████╗  ██║     ███████║██║   ██║██║        ██║   ██║     ██║   ██║  ▄███╔╝
  ██╔══╝  ██║     ██╔══██║██║   ██║██║        ██║   ██║     ╚██╗ ██╔╝ ▀▀══╝
  ███████╗╚██████╗██║  ██║╚██████╔╝╚██████╗   ██║   ███████╗ ╚████╔╝  ██╗
  ╚══════╝ ╚═════╝╚═╝  ╚═╝ ╚═════╝  ╚═════╝   ╚═╝   ╚══════╝  ╚═══╝   ╚═╝
  Python + Next.js · ElevenLabs TTS · WebSocket Bridge · Galaxy S7
BANNER
echo -e "${NC}"

PROJECT="$HOME/echoctl"

# ── 1. TERMUX BASE ────────────────────────────────────────────────────────────
info "Updating packages..."
pkg update -y && pkg upgrade -y

info "Installing base packages..."
pkg install -y python python-pip nodejs-lts ffmpeg sox portaudio \
    wget curl git make clang openssl zlib jq bluetooth

ok "Base packages ready"

# ── 2. PYTHON DEPS ────────────────────────────────────────────────────────────
info "Installing Python packages (takes ~5 min on S7)..."
pip install --upgrade pip -q
pip install -q \
    vosk sounddevice soundfile numpy scipy \
    fuzzywuzzy python-levenshtein \
    websockets requests colorama psutil \
    pyttsx3 bleak aiohttp asyncio-mqtt pyserial \
    python-dotenv elevenlabs

ok "Python packages installed"

# ── 3. VOSK MODEL ─────────────────────────────────────────────────────────────
MODELS_DIR="$PROJECT/models"
mkdir -p "$MODELS_DIR"
MODEL_NAME="vosk-model-small-en-us-0.15"
if [ ! -d "$MODELS_DIR/$MODEL_NAME" ]; then
    info "Downloading Vosk model (~40MB)..."
    wget -q --show-progress \
        "https://alphacephei.com/vosk/models/${MODEL_NAME}.zip" \
        -O "$MODELS_DIR/model.zip"
    unzip -q "$MODELS_DIR/model.zip" -d "$MODELS_DIR"
    rm "$MODELS_DIR/model.zip"
    ok "Vosk model ready"
else
    ok "Vosk model already present"
fi

# ── 4. NODE / NEXT.JS ─────────────────────────────────────────────────────────
NEXT_DIR="$PROJECT/nextjs-app"
info "Installing Next.js dependencies..."

if [ ! -f "$NEXT_DIR/package.json" ]; then
    err "nextjs-app/package.json not found — make sure project files are in $PROJECT"
fi

cd "$NEXT_DIR"

# Increase Node memory limit for S7 (limited RAM)
export NODE_OPTIONS="--max-old-space-size=1024"

npm install --prefer-offline 2>&1 | tail -5

ok "Node modules installed"

# ── 5. ENV FILE ───────────────────────────────────────────────────────────────
if [ ! -f "$NEXT_DIR/.env.local" ]; then
    info "Creating .env.local template..."
    cat > "$NEXT_DIR/.env.local" << 'ENV'
# ── ElevenLabs ────────────────────────────────────────────────────────
# Get key at: https://elevenlabs.io → Profile → API Key
ELEVENLABS_API_KEY=sk_PASTE_YOUR_KEY_HERE

# Voice ID — leave blank to auto-select, or paste from /api/voices
ELEVENLABS_VOICE_ID=

# Model: eleven_multilingual_v2 | eleven_flash_v2_5 | eleven_turbo_v2_5
ELEVENLABS_MODEL=eleven_multilingual_v2

# ── Python WebSocket server ────────────────────────────────────────────
# Usually localhost if running on same device
NEXT_PUBLIC_WS_URL=ws://localhost:8765
ENV
    warn "Edit $NEXT_DIR/.env.local and add your ELEVENLABS_API_KEY!"
else
    ok ".env.local already exists"
fi

# ── 6. PROJECT CONFIG ─────────────────────────────────────────────────────────
mkdir -p "$PROJECT"/{core,scripts,config,logs,models/custom}

if [ ! -f "$PROJECT/config/settings.json" ]; then
    cat > "$PROJECT/config/settings.json" << 'CFG'
{
  "vosk_model":            "~/echoctl/models/vosk-model-small-en-us-0.15",
  "sample_rate":           16000,
  "chunk_size":            8000,
  "wake_word":             "echo",
  "confidence_threshold":  0.65,
  "tts_rate":              160,
  "tts_volume":            0.9,
  "elevenlabs_api_key":    "",
  "elevenlabs_voice_id":   "",
  "elevenlabs_model":      "eleven_multilingual_v2",
  "el_stability":          0.5,
  "el_similarity":         0.75,
  "ws_host":               "0.0.0.0",
  "ws_port":               8765,
  "confirm_dangerous":     true,
  "battery_save_mode":     true,
  "battery_threshold":     20,
  "context_memory_size":   10
}
CFG
fi

# ── 7. LAUNCHERS ──────────────────────────────────────────────────────────────
cat > "$HOME/start_echoctl.sh" << 'LAUNCH'
#!/data/data/com.termux/files/usr/bin/bash
# Start both the Python WebSocket bridge and Next.js dashboard

PROJECT="$HOME/echoctl"
export NODE_OPTIONS="--max-old-space-size=1024"
export ELEVENLABS_API_KEY="$(grep ELEVENLABS_API_KEY "$PROJECT/nextjs-app/.env.local" | cut -d= -f2)"

echo ""
echo "  ▶ Starting ECHOCTL v2"
echo "  Python WS : ws://localhost:8765"
echo "  Dashboard  : http://localhost:3000"
echo ""

# Start Python WebSocket bridge in background
termux-wake-lock
cd "$PROJECT"
python core/ws_server.py &
PY_PID=$!
echo "  Python PID: $PY_PID"

# Start Next.js
cd "$PROJECT/nextjs-app"
npm run dev

# Cleanup on exit
kill $PY_PID 2>/dev/null
LAUNCH

cat > "$HOME/start_python_only.sh" << 'PYONLY'
#!/data/data/com.termux/files/usr/bin/bash
# Start Python voice engine only (no dashboard)
termux-wake-lock
cd "$HOME/echoctl"
python core/main.py "$@"
PYONLY

cat > "$HOME/start_ws_only.sh" << 'WSONLY'
#!/data/data/com.termux/files/usr/bin/bash
# Start WebSocket bridge only (connect dashboard from browser)
termux-wake-lock
cd "$HOME/echoctl"
python core/ws_server.py
WSONLY

chmod +x "$HOME/start_echoctl.sh" "$HOME/start_python_only.sh" "$HOME/start_ws_only.sh"

# ── 8. PERMISSIONS REMINDER ───────────────────────────────────────────────────
echo ""
warn "════════════════════════════════════════════════"
warn " Grant Android permissions to Termux:"
warn " Settings → Apps → Termux → Permissions"
warn " Enable: Microphone, Storage, Bluetooth, Location"
warn "════════════════════════════════════════════════"
echo ""

# ── 9. VERIFY ─────────────────────────────────────────────────────────────────
info "Verifying Python imports..."
python3 -c "
import vosk, sounddevice, numpy, fuzzywuzzy, websockets, elevenlabs
print('  ✓ All Python imports OK')
" || warn "Some Python imports failed — check errors above"

info "Verifying Node..."
node --version && ok "Node.js $(node --version)"

echo ""
echo -e "${GREEN}══════════════════════════════════════════════${NC}"
echo -e "${GREEN}  ECHOCTL v2 setup complete!${NC}"
echo -e "${GREEN}══════════════════════════════════════════════${NC}"
echo ""
echo -e "  1. Edit ${CYAN}$NEXT_DIR/.env.local${NC}"
echo -e "     Add your ${YELLOW}ELEVENLABS_API_KEY${NC}"
echo ""
echo -e "  2. Start everything:"
echo -e "     ${CYAN}~/start_echoctl.sh${NC}"
echo ""
echo -e "  3. Open dashboard in Termux browser:"
echo -e "     ${CYAN}http://localhost:3000${NC}"
echo ""
echo -e "  Optional — Python voice only:"
echo -e "     ${CYAN}~/start_python_only.sh${NC}"
echo ""
