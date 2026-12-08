// Natural Burmese (my) and English (en) UI Localization + Myanmar Numeral Formatting

const MY_DIGITS = ['၀','၁','၂','၃','၄','၅','၆','၇','၈','၉'];

export const STRINGS = {
  my: {
    appName: 'SABEI STUDIO',
    appSubtitle: 'စံပယ် လူမှုကွန်ရက်နှင့် အကြောင်းအရာ စီမံခန့်ခွဲရေးစနစ်',
    navHome: 'ပင်မစာမျက်နှာ',
    navContent: 'အကြောင်းအရာများ',
    navCalendar: 'ပြက္ခဒိန်',
    navAnalytics: 'စာရင်းအင်းနှင့် ရလဒ်များ',
    navTutorials: 'အသုံးပြုနည်း လမ်းညွှန်',
    navMedia: 'ဓာတ်ပုံနှင့် ဗီဒီယို',
    navKnowledge: 'အသိပညာနှင့် သုတေသန',
    navSettings: 'ဆက်တင်နှင့် စီမံခန့်ခွဲမှု',
    navAssistant: 'စံပယ် AI လက်ထောက်',
    logout: 'ထွက်ရန်',
    lightMode: 'အလင်းပုံစံ',
    darkMode: 'အမှောင်ပုံစံ',
    demoBanner: 'စမ်းသပ်ပြသမှုစနစ် (Demo Mode) — ဤဒေတာများသည် နမူနာဒေတာသာဖြစ်ပြီး စံပယ်လုပ်ငန်းဒေတာအစစ် မဟုတ်ပါ။',
    exitDemo: 'လုပ်ငန်းဒေတာအစစ်သို့ ပြန်သွားမည်',
    save: 'သိမ်းဆည်းမည်',
    cancel: 'မလုပ်တော့ပါ',
    copy: 'ကူးယူရန်',
    copied: 'ကူးယူပြီးပါပြီ',
    refresh: 'အသစ်ပြန်လည်စစ်ဆေးရန်',
    loading: 'ဖွင့်နေပါသည်...',
    unavailable: 'မရရှိသေးပါ',
  },
  en: {
    appName: 'SABEI STUDIO',
    appSubtitle: 'Sabei Social Media & Content Management System',
    navHome: 'Home',
    navContent: 'Content',
    navCalendar: 'Calendar',
    navAnalytics: 'Analytics & Results',
    navTutorials: 'Tutorials',
    navMedia: 'Media & Branding',
    navKnowledge: 'Knowledge & Research',
    navSettings: 'Settings & Admin',
    navAssistant: 'Sabei AI Assistant',
    logout: 'Sign Out',
    lightMode: 'Light Mode',
    darkMode: 'Dark Mode',
    demoBanner: 'Demo Mode Active — Sample demonstration records only (completely isolated from production data).',
    exitDemo: 'Return to Production Data',
    save: 'Save',
    cancel: 'Cancel',
    copy: 'Copy',
    copied: 'Copied to clipboard',
    refresh: 'Refresh',
    loading: 'Loading...',
    unavailable: 'Unavailable',
  },
};

export const STATUS_MY = {
  idea: 'စိတ်ကူးအဆင့်',
  draft: 'မူကြမ်း',
  awaiting_verification: 'ဥပဒေစိစစ်ရန်',
  awaiting_approval: 'အတည်ပြုချက်စောင့်နေ',
  approved: 'အတည်ပြုပြီး',
  scheduled: 'အချိန်သတ်မှတ်ပြီး',
  published: 'တင်ပြီးပါပြီ',
  archived: 'သိမ်းဆည်းထားသည်',
  cancelled: 'ပယ်ဖျက်ပြီး',
};

export const CATEGORY_MY = {
  real_estate_legal_education: 'အိမ်ခြံမြေ ဥပဒေပညာပေး',
  property_documentation: 'ပိုင်ဆိုင်မှု စာရွက်စာတမ်း အသိပညာ',
  buyer_education: 'ဝယ်ယူသူများအတွက် လမ်းညွှန်',
  seller_education: 'ရောင်းချသူများအတွက် လမ်းညွှန်',
  market_developments: 'ဈေးကွက်သတင်းနှင့် အပြောင်းအလဲ',
  ownership_concepts: 'မြေယာပိုင်ဆိုင်မှု အမျိုးအစားများ',
  scam_prevention: 'အလိမ်အညာ ကာကွယ်ရေး',
  customer_questions: 'ဖောက်သည် အမေးများသော မေးခွန်းများ',
  consultation_awareness: 'ဥပဒေနှင့် အကြံပေး ဝန်ဆောင်မှု',
  educational_quiz: 'ဗဟုသုတ မေးခွန်းလေးများ',
  relatable_humor: 'အိမ်ခြံမြေ ပေါ့ပါးဟာသ',
  seasonal_cultural: 'ရာသီအလိုက်နှင့် ယဉ်ကျေးမှု',
  company_announcement: 'ကုမ္ပဏီ အသိပေးချက်',
  property_listing: 'အိမ်ခြံမြေ ရောင်း/ငှား စာရင်း',
  general_education: 'အထွေထွေ ဗဟုသုတ',
};

export const INTEGRATION_STATUS_MY = {
  connected: 'ချိတ်ဆက်ပြီး',
  pending_authorization: 'ခွင့်ပြုချက် စောင့်ဆိုင်းနေသည်',
  pending_platform_approval: 'ပလက်ဖောင်း အတည်ပြုချက် စောင့်ဆိုင်းနေသည်',
  limited_access: 'အကန့်အသတ်ဖြင့် ချိတ်ဆက်ထားသည်',
  expired_authorization: 'ခွင့်ပြုချက် သက်တမ်းကုန်ဆုံးသွားပါပြီ',
  temporarily_unavailable: 'ယာယီ မရရှိနိုင်သေးပါ',
  not_configured: 'မချိတ်ဆက်ရသေးပါ',
};

export function t(key, lang = 'my') {
  return (STRINGS[lang] && STRINGS[lang][key]) || STRINGS.my[key] || key;
}

export function fmtNum(val, style = 'arabic') {
  if (val === null || val === undefined || val === '') return '—';
  const s = typeof val === 'number' ? val.toLocaleString('en-US') : String(val);
  if (style === 'burmese') {
    return s.replace(/[0-9]/g, (d) => MY_DIGITS[Number(d)]);
  }
  return s;
}

export function escHtml(str) {
  return String(str ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function statusBadgeClass(st) {
  if (['approved', 'scheduled', 'published', 'connected', 'verified'].includes(st)) return 'badge-green';
  if (['awaiting_verification', 'awaiting_approval', 'limited_access', 'needs_review'].includes(st)) return 'badge-amber';
  if (['cancelled', 'expired_authorization', 'failed'].includes(st)) return 'badge-red';
  return 'badge-neutral';
}
