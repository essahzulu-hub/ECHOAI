#!/data/data/com.termux/files/usr/bin/bash
# ══════════════════════════════════════════════════════════════════════════════
# SENTINEL STACK — One-shot install for Galaxy S7 (Termux)
# Installs: Python deps + Vosk model + Node.js deps
# Time: ~15 minutes on S7 over WiFi
# ══════════════════════════════════════════════════════════════════════════════
set -e
R='\033[0;31m'; G='\033[0;32m'; Y='\033[1;33m'; C='\033[0;36m'; P='\033[0;35m'; NC='\033[0m'
ok()  { echo -e "${G}[✓]${NC} $1"; }
info(){ echo -e "${C}[•]${NC} $1"; }
warn(){ echo -e "${Y}[!]${NC} $1"; }

echo -e "${P}"; cat << 'B'
  ╔══════════════════════════════════════════════════════════╗
  ║       SENTINEL STACK — FULL INSTALL                     ║
  ║  ECHOAI + GODMODE + PHANTOM SENSE + SENTINEL            ║
  ╚══════════════════════════════════════════════════════════╝
B
echo -e "${NC}"

# ── 1. TERMUX BASE ────────────────────────────────────────────────────────────
info "Checking Termux:API..."
if ! command -v termux-battery-status &>/dev/null; then
  pkg install termux-api -y
  echo ""
  warn "Install 'Termux:API' app from F-Droid:"
  warn "https://f-droid.org/packages/com.termux.api/"
  read -p "Press ENTER after installing..."
fi
ok "Termux:API present"

info "Setting up storage..."
[ ! -d "$HOME/storage" ] && termux-setup-storage && sleep 2
ok "Storage ready"

info "Updating packages..."
pkg update -y 2>/dev/null; pkg upgrade -y 2>/dev/null
ok "Packages updated"

# ── 2. SYSTEM PACKAGES ────────────────────────────────────────────────────────
info "Installing system packages..."
pkg install -y \
  python python-pip nodejs-lts \
  git wget curl ffmpeg sox portaudio \
  make cmake clang \
  openssl-dev libffi-dev zlib \
  jq zip unzip tar openssh \
  nmap zbar bluetooth \
  termux-tools i2c-tools usbutils \
  procps tsu
ok "System packages installed"

# ── 3. PYTHON PACKAGES ────────────────────────────────────────────────────────
info "Upgrading pip..."
pip install --upgrade pip -q

info "Installing Python packages (8-10 min on S7)..."

# Core
pip install -q vosk sounddevice soundfile numpy scipy

# AI / NLP
pip install -q fuzzywuzzy python-levenshtein

# ElevenLabs
pip install -q elevenlabs

# WebSocket + networking
pip install -q websockets aiohttp requests

# IoT hardware
pip install -q bleak pyserial asyncio-mqtt

# System
pip install -q psutil psutil colorama python-dotenv schedule

# TTS fallback
pip install -q pyttsx3

# Image/sensor processing
pip install -q pillow

ok "Python packages installed"

# ── 4. VOSK MODEL ─────────────────────────────────────────────────────────────
info "Downloading Vosk small English model (~40MB)..."
VOSK_DIR="$HOME/phantom/models"
VOSK_MODEL="vosk-model-small-en-us-0.15"
mkdir -p "$VOSK_DIR"
if [ ! -d "$VOSK_DIR/$VOSK_MODEL" ]; then
  wget -q --show-progress \
    "https://alphacephei.com/vosk/models/${VOSK_MODEL}.zip" \
    -O "$VOSK_DIR/model.zip"
  unzip -q "$VOSK_DIR/model.zip" -d "$VOSK_DIR"
  rm "$VOSK_DIR/model.zip"
  ok "Vosk model installed"
else
  ok "Vosk model already present"
fi

# Also symlink for godmode
mkdir -p "$HOME/godmode/models"
[ ! -d "$HOME/godmode/models/$VOSK_MODEL" ] && \
  ln -sf "$VOSK_DIR/$VOSK_MODEL" "$HOME/godmode/models/$VOSK_MODEL" 2>/dev/null || true

# ── 5. NODE DEPENDENCIES ──────────────────────────────────────────────────────
export NODE_OPTIONS="--max-old-space-size=1024"
info "Installing Next.js dependencies..."

for dir in "$HOME/echoai/nextjs-app" "$HOME/godmode/nextjs-app" "$HOME/phantom/nextjs-app"; do
  if [ -f "$dir/package.json" ]; then
    info "  npm install in $dir..."
    cd "$dir" && npm install --prefer-offline 2>&1 | tail -2
  fi
done
ok "Node dependencies installed"

# ── 6. PROJECT DIRS ───────────────────────────────────────────────────────────
info "Creating project directories..."
mkdir -p "$HOME/echoai" "$HOME/godmode"/{core,scripts,config,data,models/{custom,behavioral}}
mkdir -p "$HOME/phantom"/{core,config,data}
mkdir -p "$HOME/sentinel/logs" "$HOME/sentinel/data"
ok "Directories ready"

# ── 7. ENV FILES ──────────────────────────────────────────────────────────────
for dir in "$HOME/echoai" "$HOME/godmode/nextjs-app" "$HOME/phantom/nextjs-app"; do
  ENV="$dir/.env.local"
  if [ ! -f "$ENV" ] && [ -d "$dir" ]; then
    cat > "$ENV" << 'ENV_CONTENT'
# ElevenLabs — https://elevenlabs.io → Profile → API Keys
ELEVENLABS_API_KEY=sk_PASTE_YOUR_KEY_HERE

# Voice ID (leave blank to auto-select)
ELEVENLABS_VOICE_ID=

# Model
ELEVENLABS_MODEL=eleven_multilingual_v2

# WebSocket URLs
NEXT_PUBLIC_WS_URL=ws://localhost:8765
NEXT_PUBLIC_PHANTOM_WS=ws://localhost:8766
NEXT_PUBLIC_SENTINEL_WS=ws://localhost:8767
ENV_CONTENT
    warn "Created $ENV — add ELEVENLABS_API_KEY"
  fi
done

# ── 8. SENTINEL CONFIG ────────────────────────────────────────────────────────
[ ! -f "$HOME/sentinel_config.json" ] && cat > "$HOME/sentinel_config.json" << 'CFG'
{
  "phantom_ws":         "ws://localhost:8766",
  "godmode_ws":         "ws://localhost:8765",
  "echoai_url":         "http://localhost:6400",
  "sentinel_ws_port":   8767,
  "elevenlabs_api_key": "",
  "elevenlabs_voice_id":"",
  "trusted_phone":      "",
  "guardian_enabled":   true,
  "health_enabled":     true,
  "emergency_enabled":  true,
  "narrator_enabled":   true,
  "predictor_enabled":  true,
  "min_alert_interval_s": 60,
  "fall_detection_threshold_mg": 800,
  "known_devices": []
}
CFG

# ── 9. TERMUX PROPERTIES ─────────────────────────────────────────────────────
mkdir -p ~/.termux
cat > ~/.termux/termux.properties << 'PROPS'
allow-external-apps = true
back-key = escape
bell-character = ignore
PROPS
termux-reload-settings 2>/dev/null || true

# ── 10. LAUNCHER ─────────────────────────────────────────────────────────────
chmod +x "$HOME/start_sentinel.sh" 2>/dev/null || true

# ── 11. ANDROID PERMISSIONS ──────────────────────────────────────────────────
echo ""
warn "══════════════════════════════════════════════════════════"
warn " GRANT ANDROID PERMISSIONS (required for all sensors)"
warn " Settings → Apps → Termux → Permissions → Enable ALL"
warn ""
warn " OR from a PC via ADB:"
warn "  adb shell pm grant com.termux android.permission.RECORD_AUDIO"
warn "  adb shell pm grant com.termux android.permission.BLUETOOTH"
warn "  adb shell pm grant com.termux android.permission.BLUETOOTH_ADMIN"
warn "  adb shell pm grant com.termux android.permission.ACCESS_FINE_LOCATION"
warn "  adb shell pm grant com.termux android.permission.CAMERA"
warn "  adb shell pm grant com.termux android.permission.READ_SMS"
warn "  adb shell pm grant com.termux android.permission.SEND_SMS"
warn "  adb shell pm grant com.termux android.permission.CALL_PHONE"
warn "  adb shell pm grant com.termux android.permission.WRITE_EXTERNAL_STORAGE"
warn "  adb shell pm grant com.termux android.permission.READ_CONTACTS"
warn "══════════════════════════════════════════════════════════"
echo ""

# ── 12. VERIFY ───────────────────────────────────────────────────────────────
info "Verifying Python imports..."
python3 -c "
pkgs = ['vosk','sounddevice','numpy','scipy','websockets','elevenlabs','psutil','bleak','fuzzywuzzy']
ok = []; fail = []
for p in pkgs:
    try: __import__(p); ok.append(p)
    except: fail.append(p)
print('  OK:',', '.join(ok))
if fail: print('  MISSING:',', '.join(fail))
"
info "Node: $(node --version)"

echo ""
echo -e "${P}══════════════════════════════════════════════════${NC}"
echo -e "${P}  SENTINEL STACK install complete!${NC}"
echo -e "${P}══════════════════════════════════════════════════${NC}"
echo ""
echo -e "  ${Y}Step 1:${NC} Add your ElevenLabs key to:"
echo -e "    ${C}~/echoai/.env.local${NC}"
echo -e "    ${C}nano ~/echoai/.env.local${NC}"
echo ""
echo -e "  ${Y}Step 2:${NC} Edit Sentinel config:"
echo -e "    ${C}nano ~/sentinel_config.json${NC}"
echo -e "    Add trusted_phone for emergency SMS"
echo ""
echo -e "  ${Y}Step 3:${NC} Start everything:"
echo -e "    ${C}bash ~/start_sentinel.sh${NC}"
echo ""
echo -e "  ${Y}Step 4:${NC} Open Chrome on S7:"
echo -e "    ${C}http://localhost:3000${NC}"
echo -e "    Tap ${Y}👁 Sense${NC} tab"
echo ""
