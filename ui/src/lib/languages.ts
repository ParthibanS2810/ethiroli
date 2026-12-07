export interface LanguageOption {
  code: string;
  name: string;
  native: string;
  indic?: boolean;
}

export const STUDIO_LANGUAGES: LanguageOption[] = [
  { code: "ta", name: "Tamil", native: "தமிழ்", indic: true },
  { code: "hi", name: "Hindi", native: "हिन्दी", indic: true },
  { code: "te", name: "Telugu", native: "తెలుగు", indic: true },
  { code: "ml", name: "Malayalam", native: "മലയാളം", indic: true },
  { code: "kn", name: "Kannada", native: "ಕನ್ನಡ", indic: true },
  { code: "mr", name: "Marathi", native: "मराठी", indic: true },
  { code: "bn", name: "Bengali", native: "বাংলা", indic: true },
  { code: "pa", name: "Punjabi", native: "ਪੰਜਾਬੀ", indic: true },
  { code: "en", name: "English", native: "English" },
  { code: "ja", name: "Japanese", native: "日本語" },
  { code: "ko", name: "Korean", native: "한국어" },
  { code: "es", name: "Spanish", native: "Español" },
  { code: "fr", name: "French", native: "Français" },
  { code: "de", name: "German", native: "Deutsch" },
  { code: "uk", name: "Ukrainian", native: "Українська" },
  { code: "ar", name: "Arabic", native: "العربية" },
];
