#!/data/data/com.termux/files/usr/bin/bash
# ══════════════════════════════════════════════════════════════════════════════
# ECHOCTL GODMODE — Complete Install Script for Galaxy S7 (Termux)
# Run: bash install_godmode.sh
# Time: ~15 min on S7 (downloads ~200MB)
# ══════════════════════════════════════════════════════════════════════════════
set -e
R='\033[0;31m'; G='\033[0;32m'; Y='\033[1;33m'; C='\033[0;36m'; NC='\033[0m'
info(){ echo -e "${C}[•]${NC} $1"; }
ok(){   echo -e "${G}[✓]${NC} $1"; }
warn(){ echo -e "${Y}[!]${NC} $1"; }

clear
cat << 'BANNER'
  ██████╗  ██████╗ ██████╗ ███╗   ███╗ ██████╗ ██████╗ ███████╗
 ██╔════╝ ██╔═══██╗██╔══██╗████╗ ████║██╔═══██╗██╔══██╗██╔════╝
 ██║  ███╗██║   ██║██║  ██║██╔████╔██║██║   ██║██║  ██║█████╗
 ██║   ██║██║   ██║██║  ██║██║╚██╔╝██║██║   ██║██║  ██║██╔══╝
 ╚██████╔╝╚██████╔╝██████╔╝██║ ╚═╝ ██║╚██████╔╝██████╔╝███████╗
  ╚═════╝  ╚═════╝ ╚═════╝ ╚═╝     ╚═╝ ╚═════╝ ╚═════╝ ╚══════╝
  MAXIMUM DEVICE CONTROL · Galaxy S7 · Termux GODMODE
BANNER
echo ""

PROJECT="$HOME/godmode"
VOSK_DIR="$PROJECT/models"
VOSK_MODEL="vosk-model-small-en-us-0.15"

# ════════════════════════════════════════════════════════════════
# 1. TERMUX REQUIREMENTS CHECK
# ════════════════════════════════════════════════════════════════
info "Checking Termux:API..."
if ! command -v termux-battery-status &>/dev/null; then
  warn "termux-api package not found. Installing..."
  pkg install termux-api -y
  echo ""
  warn "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  warn " REQUIRED: Install Termux:API app from F-Droid"
  warn " https://f-droid.org/packages/com.termux.api/"
  warn " Then: Settings → Apps → Termux → Permissions"
  warn " Enable ALL permissions including Microphone"
  warn "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  read -p "Press ENTER after installing Termux:API app..."
fi
ok "Termux:API present"

# ════════════════════════════════════════════════════════════════
# 2. STORAGE SETUP
# ════════════════════════════════════════════════════════════════
info "Setting up storage access..."
if [ ! -d "$HOME/storage" ]; then
  termux-setup-storage
  sleep 2
fi
ok "Storage ready"

# ════════════════════════════════════════════════════════════════
# 3. CORE SYSTEM PACKAGES
# ════════════════════════════════════════════════════════════════
info "Updating package database..."
pkg update -y 2>/dev/null; pkg upgrade -y 2>/dev/null
ok "Package database updated"

info "Installing core system packages..."
pkg install -y \
  python python-pip \
  nodejs-lts \
  git wget curl \
  ffmpeg sox portaudio \
  make cmake clang \
  openssl-dev libffi-dev zlib \
  libjpeg-turbo libpng \
  jq zip unzip tar \
  openssh \
  nmap \
  zbar \
  bluetooth \
  termux-tools \
  i2c-tools \
  usbutils \
  procps \
  proot \
  tsu
ok "Core packages installed"

# ════════════════════════════════════════════════════════════════
# 4. PYTHON PACKAGES — ALL dependencies
# ════════════════════════════════════════════════════════════════
info "Upgrading pip..."
pip install --upgrade pip --quiet

info "Installing Python packages (this takes ~8 min on S7)..."

# Core voice / STT
pip install -q vosk sounddevice soundfile numpy scipy

# NLP / intent
pip install -q fuzzywuzzy python-levenshtein

# ElevenLabs TTS
pip install -q elevenlabs

# IoT hardware
pip install -q bleak pyserial asyncio-mqtt aiohttp

# WebSocket server
pip install -q websockets

# System monitoring
pip install -q psutil

# TTS fallbacks
pip install -q pyttsx3

# Utilities
pip install -q requests colorama python-dotenv schedule pillow

# Arduino / serial tools
pip install -q pyserial

# Sensor processing
pip install -q scipy

# GPIO (Raspberry Pi compat shim — useful if GPIO adapter attached)
pip install -q RPi.GPIO 2>/dev/null || true   # non-fatal

ok "Python packages installed"

# ════════════════════════════════════════════════════════════════
# 5. NODE / NEXT.JS
# ════════════════════════════════════════════════════════════════
export NODE_OPTIONS="--max-old-space-size=1024"

info "Installing Next.js dependencies..."
NEXT_DIR="$PROJECT/nextjs-app"
if [ -f "$NEXT_DIR/package.json" ]; then
  cd "$NEXT_DIR"
  npm install --prefer-offline 2>&1 | tail -3
  ok "Next.js dependencies installed"
else
  warn "nextjs-app/package.json not found — copy project files first"
fi

# ════════════════════════════════════════════════════════════════
# 6. VOSK SPEECH MODEL
# ════════════════════════════════════════════════════════════════
mkdir -p "$VOSK_DIR"
if [ ! -d "$VOSK_DIR/$VOSK_MODEL" ]; then
  info "Downloading Vosk small English model (~40MB)..."
  wget -q --show-progress \
    "https://alphacephei.com/vosk/models/${VOSK_MODEL}.zip" \
    -O "$VOSK_DIR/model.zip"
  unzip -q "$VOSK_DIR/model.zip" -d "$VOSK_DIR"
  rm "$VOSK_DIR/model.zip"
  ok "Vosk model installed: $VOSK_MODEL"
else
  ok "Vosk model already present"
fi

# ════════════════════════════════════════════════════════════════
# 7. PROJECT DIRECTORIES
# ════════════════════════════════════════════════════════════════
info "Creating project directories..."
mkdir -p "$PROJECT"/{core,scripts,config,logs,models/{custom,behavioral}}
chmod 700 "$PROJECT/config"
ok "Directories ready"

# ════════════════════════════════════════════════════════════════
# 8. .ENV FILE
# ════════════════════════════════════════════════════════════════
if [ ! -f "$NEXT_DIR/.env.local" ] && [ -d "$NEXT_DIR" ]; then
  info "Creating .env.local template..."
  cat > "$NEXT_DIR/.env.local" << 'ENV'
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# ECHOCTL GODMODE — Environment Configuration
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# ElevenLabs — https://elevenlabs.io → Profile → API Keys
ELEVENLABS_API_KEY=sk_PASTE_YOUR_KEY_HERE

# Voice ID — leave blank to auto-select first available voice
ELEVENLABS_VOICE_ID=

# Model: eleven_multilingual_v2 (best) | eleven_flash_v2_5 (fastest)
ELEVENLABS_MODEL=eleven_multilingual_v2

# WebSocket bridge (Python server, same device)
NEXT_PUBLIC_WS_URL=ws://localhost:8765
ENV
  warn "Edit $NEXT_DIR/.env.local — add ELEVENLABS_API_KEY"
fi

# ════════════════════════════════════════════════════════════════
# 9. ANDROID PERMISSIONS VIA ADB (instructions)
# ════════════════════════════════════════════════════════════════
echo ""
warn "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
warn " ANDROID PERMISSIONS — Run from a PC with ADB:"
warn ""
warn "   adb shell pm grant com.termux android.permission.RECORD_AUDIO"
warn "   adb shell pm grant com.termux android.permission.BLUETOOTH"
warn "   adb shell pm grant com.termux android.permission.BLUETOOTH_ADMIN"
warn "   adb shell pm grant com.termux android.permission.ACCESS_FINE_LOCATION"
warn "   adb shell pm grant com.termux android.permission.CAMERA"
warn "   adb shell pm grant com.termux android.permission.READ_SMS"
warn "   adb shell pm grant com.termux android.permission.SEND_SMS"
warn "   adb shell pm grant com.termux android.permission.CALL_PHONE"
warn "   adb shell pm grant com.termux android.permission.READ_CONTACTS"
warn "   adb shell pm grant com.termux android.permission.WRITE_EXTERNAL_STORAGE"
warn "   adb shell pm grant com.termux android.permission.READ_EXTERNAL_STORAGE"
warn ""
warn " Or: Settings → Apps → Termux → Permissions → Enable all"
warn "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# ════════════════════════════════════════════════════════════════
# 10. LAUNCHERS
# ════════════════════════════════════════════════════════════════
info "Creating launch scripts..."

cat > "$HOME/godmode.sh" << 'LAUNCH'
#!/data/data/com.termux/files/usr/bin/bash
# ECHOCTL GODMODE — Start all engines
PROJECT="$HOME/godmode"
export NODE_OPTIONS="--max-old-space-size=1024"
export ELEVENLABS_API_KEY="$(grep ELEVENLABS_API_KEY "$PROJECT/nextjs-app/.env.local" 2>/dev/null | cut -d= -f2)"

echo ""
echo "  ████  ECHOCTL GODMODE  ████"
echo "  WebSocket : ws://localhost:8765"
echo "  Dashboard : http://localhost:3000"
echo ""

termux-wake-lock

# Start Python WebSocket + all engines
cd "$PROJECT"
python core/godmode_server.py &
PY_PID=$!
echo "  Python PID : $PY_PID"

# Start Next.js
cd "$PROJECT/nextjs-app"
npm run dev

# Cleanup
kill $PY_PID 2>/dev/null
LAUNCH

cat > "$HOME/godmode_python.sh" << 'PYONLY'
#!/data/data/com.termux/files/usr/bin/bash
# Python GODMODE engines only (no dashboard)
termux-wake-lock
cd "$HOME/godmode"
python core/godmode_server.py
PYONLY

cat > "$HOME/godmode_voice.sh" << 'VOICE'
#!/data/data/com.termux/files/usr/bin/bash
# Voice pipeline only (no WS, no Next.js)
termux-wake-lock
cd "$HOME/godmode"
python core/main.py "$@"
VOICE

chmod +x "$HOME/godmode.sh" "$HOME/godmode_python.sh" "$HOME/godmode_voice.sh"
ok "Launch scripts created"

# ════════════════════════════════════════════════════════════════
# 11. VERIFY
# ════════════════════════════════════════════════════════════════
info "Verifying Python imports..."
python3 -c "
imports = ['vosk','sounddevice','numpy','fuzzywuzzy','websockets','elevenlabs','psutil','bleak']
failed = []
for m in imports:
    try: __import__(m); print(f'  ✓ {m}')
    except ImportError: print(f'  ✗ {m}  ← pip install {m}'); failed.append(m)
if failed: print(f'\\nMissing: {failed}')
else: print('\\nAll imports OK')
"

info "Node.js version: $(node --version 2>/dev/null || echo 'not found')"

# ════════════════════════════════════════════════════════════════
# DONE
# ════════════════════════════════════════════════════════════════
echo ""
echo -e "${G}══════════════════════════════════════════════════${NC}"
echo -e "${G}  ECHOCTL GODMODE install complete!${NC}"
echo -e "${G}══════════════════════════════════════════════════${NC}"
echo ""
echo -e "  ${Y}Step 1:${NC} Edit ${C}~/godmode/nextjs-app/.env.local${NC}"
echo -e "          Add your ${Y}ELEVENLABS_API_KEY=sk_...${NC}"
echo ""
echo -e "  ${Y}Step 2:${NC} Start GODMODE:"
echo -e "          ${C}~/godmode.sh${NC}              # full stack"
echo -e "          ${C}~/godmode_python.sh${NC}       # Python engines only"
echo ""
echo -e "  ${Y}Step 3:${NC} Open Chrome on S7:"
echo -e "          ${C}http://localhost:3000${NC}"
echo ""
echo -e "  ${Y}Bluetooth scan:${NC}    bash ~/godmode/scripts/bt_scan.sh"
echo -e "  ${Y}Robot sketch:${NC}      python ~/godmode/scripts/robot_serial.py --sketch"
echo -e "  ${Y}Sensor monitor:${NC}    bash ~/godmode/scripts/sensor_monitor.sh 60"
echo ""
