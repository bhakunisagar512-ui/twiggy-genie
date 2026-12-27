import type { Language, User } from "@/types";

export type Lang = "en" | "hi";
/** UI language: Hindi only when the user chose Hindi ("auto" only affects chat/voice replies). */
export const uiLang = (u?: Pick<User, "language"> | null): Lang => (u?.language === "hi" ? "hi" : "en");

const S = {
  newConv: ["New conversation", "नई बातचीत"],
  history: ["History", "इतिहास"],
  noConvs: ["No conversations yet", "अभी कोई बातचीत नहीं"],
  orders: ["Orders & tracking", "ऑर्डर और ट्रैकिंग"],
  favorites: ["Favorites", "पसंदीदा"],
  profile: ["Profile & settings", "प्रोफ़ाइल और सेटिंग"],
  notifTag: ["Order notifications ({n} unread)", "ऑर्डर सूचनाएँ ({n} अपठित)"],
  notifNone: ["No order updates yet", "अभी कोई ऑर्डर अपडेट नहीं"],
  yourOrders: ["Your orders", "आपके ऑर्डर"],
  active: ["In progress", "चल रहे"],
  delivered: ["Delivered", "डिलीवर हुए"],
  cancelled: ["Cancelled", "रद्द किए गए"],
  noOrders: ["No orders yet. Ask Genie to order something!", "अभी कोई ऑर्डर नहीं। Genie से कुछ ऑर्डर करने को कहें!"],
  pickOrder: ["Select an order to see its tracking", "ट्रैकिंग देखने के लिए ऑर्डर चुनें"],
  cancelOrder: ["Cancel order", "ऑर्डर रद्द करें"],
  orderCancelled: ["This order was cancelled", "यह ऑर्डर रद्द कर दिया गया था"],
  minLeft: ["~{n} min left", "~{n} मिनट बाकी"],
  PLACED: ["Placed", "ऑर्डर दिया"],
  ACCEPTED: ["Accepted", "स्वीकार हुआ"],
  PREPARING: ["Preparing", "तैयार हो रहा है"],
  OUT_FOR_DELIVERY: ["Out for delivery", "डिलीवरी के लिए निकला"],
  DELIVERED: ["Delivered", "डिलीवर हुआ"],
  CANCELLED: ["Cancelled", "रद्द"],
  favTitle: ["Your favorites", "आपके पसंदीदा"],
  favRestaurants: ["Restaurants", "रेस्टोरेंट"],
  favDishes: ["Dishes", "व्यंजन"],
  favEmpty: ["Tap the heart on a restaurant or dish to save it here.", "किसी रेस्टोरेंट या व्यंजन पर दिल दबाकर यहाँ सहेजें।"],
  closed: ["Closed", "बंद"],
  notSafe: ["Not safe for your profile", "आपकी प्रोफ़ाइल के लिए सुरक्षित नहीं"],
  orderThis: ["Order", "ऑर्डर करें"],
  favAdd: ["Add to favorites", "पसंदीदा में जोड़ें"],
  favRemove: ["Remove from favorites", "पसंदीदा से हटाएँ"],
  craving: ["What are you craving?", "आज क्या खाने का मन है?"],
  usualQ: ["Would you like to order your usual?", "क्या आप अपना हमेशा वाला ऑर्डर करना चाहेंगे?"],
  usualYes: ["Yes, preview it", "हाँ, प्रीव्यू दिखाएँ"],
  usualAsk: ["Order my usual", "मेरा हमेशा वाला ऑर्डर करें"],
  placeholder: ["Ask Genie to order, modify, track or cancel…", "Genie से ऑर्डर, बदलाव, ट्रैक या रद्द करने को कहें…"],
  language: ["Language", "भाषा"],
  micStart: ["Start voice conversation", "वॉइस बातचीत शुरू करें"],
  micStop: ["Stop listening", "सुनना बंद करें"],
  mute: ["Mute Genie's voice", "Genie की आवाज़ बंद करें"],
  unmute: ["Unmute Genie's voice", "Genie की आवाज़ चालू करें"],
  vOff: ["Voice off", "वॉइस बंद"],
  vListening: ["Listening…", "सुन रहा हूँ…"],
  vHearing: ["Hearing you…", "आपकी बात सुन रहा हूँ…"],
  vTranscribing: ["Transcribing…", "लिख रहा हूँ…"],
  vSpeaking: ["Speaking… talk to interrupt", "बोल रहा हूँ… बीच में बोलकर रोकें"],
  vMuted: ["muted", "म्यूट"],
  vNoMic: ["Microphone access was blocked. Allow it in your browser's site settings, then tap the mic again.", "माइक्रोफ़ोन की अनुमति नहीं मिली। ब्राउज़र की साइट सेटिंग में अनुमति दें और फिर माइक दबाएँ।"],
  vNoDevice: ["No microphone was found.", "कोई माइक्रोफ़ोन नहीं मिला।"],
  vUnsupported: ["Voice isn't supported in this browser. You can keep typing.", "इस ब्राउज़र में वॉइस उपलब्ध नहीं है। आप टाइप करते रह सकते हैं।"],
  vNotConfigured: ["Voice isn't set up on this server yet. You can keep typing.", "इस सर्वर पर वॉइस अभी सेट नहीं है। आप टाइप करते रह सकते हैं।"],
  vNetwork: ["Voice connection problem. Check your network; Genie is still listening.", "वॉइस कनेक्शन में समस्या। नेटवर्क जाँचें; Genie अभी भी सुन रहा है।"],
  vFailed: ["Couldn't process that audio. Please try again.", "यह ऑडियो समझ नहीं आया। कृपया फिर कोशिश करें।"],
  vNoSpeech: ["I didn't catch that. Please try again.", "मुझे सुनाई नहीं दिया। कृपया फिर बोलें।"],
  vNoHindiVoice: ["No Hindi voice is installed on this device, so Genie's reply is shown as text only.", "इस डिवाइस पर हिंदी आवाज़ उपलब्ध नहीं है, इसलिए जवाब सिर्फ़ टेक्स्ट में दिखेगा।"],
  save: ["Save preferences", "सेव करें"],
} as const;

export type Key = keyof typeof S;
export function t(lang: Lang, key: Key, vars: Record<string, string | number> = {}): string {
  let s: string = S[key][lang === "hi" ? 1 : 0];
  for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, String(v));
  return s;
}
export const LANGUAGE_LABELS: Record<Language, string> = { en: "English", hi: "हिन्दी", auto: "Auto" };
