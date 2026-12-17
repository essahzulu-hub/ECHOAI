/**
 * ECHOAI — Gemini API Test Script
 * Run: node test-gemini.js
 * Tests your Gemini key and internet connection step by step
 */
'use strict';

const fs   = require('fs');
const path = require('path');

// Load .env if it exists
const envFile = path.join(__dirname, '.env');
if (fs.existsSync(envFile)) {
  const lines = fs.readFileSync(envFile, 'utf8').split('\n');
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const eqIdx = trimmed.indexOf('=');
    if (eqIdx > 0) {
      const k = trimmed.slice(0, eqIdx).trim();
      const v = trimmed.slice(eqIdx + 1).trim().replace(/^["']|["']$/g, '');
      if (!process.env[k]) process.env[k] = v;
    }
  }
  console.log('✓ Loaded .env file');
} else {
  console.log('⚠ No .env file found');
}

const KEY = process.env.GEMINI_API_KEY;

async function runTests() {
  console.log('\n═══════════════════════════════════════');
  console.log('  ECHOAI Gemini Connectivity Test');
  console.log('═══════════════════════════════════════\n');

  // Test 1: Node version
  console.log('TEST 1: Node.js version');
  const major = parseInt(process.version.slice(1));
  if (major >= 18) {
    console.log(`  ✓ Node ${process.version} — fetch built-in supported\n`);
  } else {
    console.log(`  ✗ Node ${process.version} — need v18+. Run: pkg install nodejs-lts\n`);
    process.exit(1);
  }

  // Test 2: API key present
  console.log('TEST 2: Gemini API key');
  if (!KEY || KEY === 'YOUR_GEMINI_KEY_HERE' || KEY.length < 20) {
    console.log('  ✗ No valid API key found!');
    console.log('  → Create .env file: echo "GEMINI_API_KEY=your_key" > .env');
    console.log('  → Get key at: aistudio.google.com/app/apikey\n');
    process.exit(1);
  }
  console.log(`  ✓ Key found: ${KEY.slice(0,8)}...${KEY.slice(-4)} (${KEY.length} chars)\n`);

  // Test 3: Internet connectivity
  console.log('TEST 3: Internet connectivity');
  try {
    const pingRes = await fetch('https://www.google.com', { method:'HEAD', signal: AbortSignal.timeout(8000) });
    console.log(`  ✓ Internet OK (${pingRes.status})\n`);
  } catch(err) {
    console.log('  ✗ No internet connection!');
    console.log('  → Make sure Termux has internet permission');
    console.log('  → Try: pkg install termux-api\n');
    process.exit(1);
  }

  // Test 4: Gemini API endpoint reachable
  console.log('TEST 4: Gemini API reachable');
  const endpoint = `https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key=${KEY}`;
  try {
    const headRes = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        contents: [{ role:'user', parts:[{ text:'Reply with only the word: CONNECTED' }] }],
        generationConfig: { maxOutputTokens:10, temperature:0 }
      }),
      signal: AbortSignal.timeout(20000)
    });

    const raw  = await headRes.text();
    const data = JSON.parse(raw);

    if (headRes.ok) {
      const reply = data?.candidates?.[0]?.content?.parts?.[0]?.text || '(empty)';
      console.log(`  ✓ Gemini responded: "${reply.trim()}"`);
      console.log('\n═══════════════════════════════════════');
      console.log('  ALL TESTS PASSED — ECHOAI is ready!');
      console.log('  Run: node server.js');
      console.log('  Open: http://localhost:3000');
      console.log('═══════════════════════════════════════\n');
    } else {
      const errMsg = data?.error?.message || raw.slice(0, 200);
      console.log(`  ✗ Gemini returned error ${headRes.status}: ${errMsg}`);
      if (headRes.status === 400) console.log('  → Invalid request format');
      if (headRes.status === 401 || headRes.status === 403) {
        console.log('  → API key is invalid or expired');
        console.log('  → Go to aistudio.google.com/app/apikey and create a new key');
        console.log('  → Update .env: GEMINI_API_KEY=your_new_key');
      }
      if (headRes.status === 429) console.log('  → Rate limit hit — wait 1 minute and try again');
    }
  } catch(err) {
    console.log(`  ✗ Request failed: ${err.message}`);
    if (err.name === 'TimeoutError') console.log('  → Request timed out — check internet speed');
    else console.log('  → Network error — check Termux internet permissions');
  }
}

runTests().catch(err => {
  console.error('Unexpected error:', err.message);
});
