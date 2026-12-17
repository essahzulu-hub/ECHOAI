// test_openai.js
const fetch = require("node-fetch"); // Make sure node-fetch is installed
const API_KEY = "YOUR_API_KEY_HERE"; // Replace with your OpenAI API key

async function testOpenAI() {
  try {
    const response = await fetch("https://api.openai.com/v1/chat/completions", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": `Bearer ${API_KEY}`,
      },
      body: JSON.stringify({
        model: "gpt-5-mini",
        messages: [{ role: "user", content: "Hello, test connection!" }],
      }),
    });

    if (!response.ok) {
      console.log("HTTP error:", response.status, response.statusText);
      const errorText = await response.text();
      console.log("Error details:", errorText);
      return;
    }

    const data = await response.json();
    console.log("✅ Connection successful! Response:");
    console.log(data);
  } catch (err) {
    console.log("❌ Fetch failed:", err.message);
  }
}

testOpenAI();
