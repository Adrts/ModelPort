const NON_CHAT_PATTERNS = [
  /embed/i,
  /(^|[/_.-])bge([/_.-]|$)/i,
  /(^|[/_.-])gte([/_.-]|$)/i,
  /(^|[/_.-])e5([/_.-]|$)/i,
  /rerank/i,
  /whisper/i,
  /asr/i,
  /speech-recognition/i,
  /tts/i,
  /text-to-speech/i,
  /speech/i,
  /transcri/i,
  /voice/i,
  /gsr/i,
  /dall-?e/i,
  /stable-diffusion/i,
  /sdxl/i,
  /(^|[/_.-])flux([/_.-]|$)/i,
  /kolors/i,
  /image/i,
  /captioner/i,
  /ocr/i,
  /moderation/i,
  /(^|[/_.-])audio([/_.-]|$)/i,
  /(^|[/_.-])realtime([/_.-]|$)/i,
  /(^|[/_.-])realtime/i,
];

export function isChatModel(id) {
  return !NON_CHAT_PATTERNS.some((re) => re.test(String(id || "")));
}

export function prettyModelName(id) {
  let s = String(id || "").split("/").pop() || String(id || "");
  s = s.replace(/:(free|nitro)$/i, "");
  s = s.replace(/[-_]+/g, " ").replace(/\s+/g, " ").trim();
  const brands = {
    deepseek: "DeepSeek",
    qwen: "Qwen",
    glm: "GLM",
    gpt: "GPT",
    claude: "Claude",
    gemini: "Gemini",
    llama: "Llama",
    mistral: "Mistral",
    ernie: "ERNIE",
    kimi: "Kimi",
    minimax: "MiniMax",
    mimo: "MiMo",
    hunyuan: "Hunyuan",
    step: "Step",
    grok: "Grok",
    ovis: "Ovis",
    internvl: "InternVL",
    pixtral: "Pixtral",
    llava: "LLaVA",
    vl: "VL",
  };
  return s
    .split(" ")
    .map((part) => {
      if (!part) return part;
      const key = part.toLowerCase();
      if (brands[key]) return brands[key];
      if (/^(ai|api|moe|llm|tts|ocr|omni)$/i.test(part)) return part.toUpperCase();
      return part.charAt(0).toUpperCase() + part.slice(1);
    })
    .join(" ");
}
