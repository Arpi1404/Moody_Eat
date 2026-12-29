// Museums where "nothing you say can be true" is no joke: they remember people
// who suffered or died, or somebody's faith or leader. The server never picks
// one for the museum card. This is for one that a visitor types in.
//
// The same words as _NOT_A_JOKE_RE and _MEMORIAL_RE in backend/quest_cards.py:
// change both. `npm test` compares them.

const WORDS = [
  // War and those who fought.
  String.raw`\bwars?\b|\bmilitary\b|\barmy\b|\bnav(?:y|al)\b|\bair\s?force\b|\bregiment\w*|\bpolice\b`,
  String.raw`|\bsoldiers?\b|\bveterans?\b|\banzac\b|\bsainik\b|\bnausena\b|\bkargil\b|\bina\b`,
  String.raw`|\bazad\s+hind\b|\bmartyrs?\b|\bshah?eed\w*|\bshaurya\b|\bveer\b|\bvijay\b`,
  // Crimes, and those they were done to.
  String.raw`|\bgenocid\w*|\bholocaust\b|\bauschwitz\b|\bbirkenau\b|\b(?:concentration|death)\s+camp\b`,
  String.raw`|\byad\s+vashem\b|\banne\s+frank\b|\bmurder\w*|\btorture\b|\bkilling\b|\bchoeung\b`,
  String.raw`|\btuol\s+sleng\b|\bsrebrenica\b|\bmassacre\b|\bjallianwala\b|\bpartition\b|\boccupation\b`,
  String.raw`|\bgulag\b|\bkgb\b|\bstasi\b|\bterror\w*|\b9/11\b|\bslave\w*|\blynching\b|\bapartheid\b`,
  String.raw`|\brobben\b|\bdistrict\s+six\b|\bprisons?\b|\bjail\b|\bcellular\b|\bhiroshima\b`,
  String.raw`|\bnagasaki\b|\batomic\b|\bchernobyl\b|\bpeace\b|\btragedy\b|\bbhopal\s+gas\b`,
  String.raw`|\b(?:human|civil)\s+rights\b`,
  // A nation's freedom and its leaders.
  String.raw`|\bfreedom\b|\bliberation\b|\bindependence\b|\bkranti\b|\bmukti\w*|\b1857\b`,
  String.raw`|\bremember\w*|\bremembrance\b|\bsma+ra?k\b|\bsmriti\b|\bsamadhi\b|\bmausoleum\b`,
  String.raw`|\bashram\b|\bgandhi\w*|\bmahatma\b|\bbapu\b|\bindira\b|\bcharkha\b|\bambedkar\b`,
  String.raw`|\bnehru\b|\bteen\s+murti\b|\bshastri\b|\bpatel\b|\bsardar\s+sangrahalaya\b|\bbose\b`,
  String.raw`|\bnetaji\b|\bbhagat\s+singh\b|\bsavarkar\b|\btagore\b|\brabindra\b|\bvivekanand\w*`,
  String.raw`|\bbangabandhu\b|\bmujib\w*|\bprime\s+ministers?\b|\bprad?han\s?mantri\b|\bpresident\w*`,
  // A faith.
  String.raw`|\bsikh\b|\bkhalsa\b|\bguru?dwara\b|\bbuddh\w*|\bjain\b|\bislam\w*|\bmosque\b|\bmasjid\b`,
  String.raw`|\bjewish\b|\bbib(?:le|lical)\b|\bchrist\w*|\bchurch\b|\bcathedral\b|\bhindu\b`,
  String.raw`|\bmandir\b|\btemple\b`,
  // Living people, illness and the body.
  String.raw`|\btribal\b|\banatomy\b|\bbrain\b|\bcancer\b|\bmedical\b|\bhospital\b|\bred\s+cross\b`,
  // Offices and halls that Google files as museums.
  String.raw`|\bdirectorate\b|\bdepartment\b|\bconvention\b`,
]

export const NOT_A_JOKE = new RegExp(WORDS.join(''), 'i')

/** Whether a museum's name says that nobody should make up stories there. */
export function isNoJoke(name: string): boolean {
  // Any memorial but the Victoria Memorial, a palace full of paintings.
  const others = name.replace(/\bvictoria memorial\b/gi, '')
  return NOT_A_JOKE.test(name) || /\bmemorial\b/i.test(others)
}
