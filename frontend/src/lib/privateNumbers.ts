/**
 * Does a text look as if it holds a phone number, a NIN (11 digits) or a voter card
 * number (19 letters and digits)? Such a text is never saved on the device. In doubt the
 * answer is yes: then a question is only not saved.
 */
const DATES = /\b(?:19|20)\d{2}-\d{2}-\d{2}\b|\b\d{1,2}[-/.]\d{1,2}[-/.](?:19|20)\d{2}\b/g;
const LONG_NUMBER = /\d(?:[\s().+-]*\d){9,}/;
const CARD_NUMBER = /\b[0-9a-z]{4}[\s-]?[0-9a-z]{4}[\s-]?[0-9a-z]{4}[\s-]?[0-9a-z]{4}[\s-]?[0-9a-z]{3}\b/gi;
// "my NIN is 12345 6", "VIN: 90F5B": part of a number beside the name of the number.
const NAMED_NUMBER =
  /\b(?:nin|vin|bvn|phone|mobile|whatsapp|call me|national identity|voter'?s? (?:card|identification) (?:number|no))\b\D{0,25}(?:\d[\s-]*){5,}/i;
const DIGIT = '(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple)';
const SPOKEN_NUMBER = new RegExp(`\\b${DIGIT}(?:[\\s,-]+${DIGIT}){6,}\\b`, 'i');

export function looksPrivate(text: string): boolean {
  const rest = text.normalize('NFKC').replace(DATES, ' date ');
  if (LONG_NUMBER.test(rest) || NAMED_NUMBER.test(rest) || SPOKEN_NUMBER.test(rest)) return true;
  return (rest.match(CARD_NUMBER) ?? []).some((found) => (found.match(/\d/g) ?? []).length >= 6);
}

/**
 * The text without the numbers that stand in the official page behind it, such as INEC's own
 * line. `numbers` holds their digits; in the text they may have spaces or dashes in between.
 */
export function withoutNumbers(text: string, numbers: readonly string[]): string {
  return numbers
    .filter((digits) => /^\d{5,}$/.test(digits))
    .reduce((rest, digits) => rest.replace(new RegExp(`(?<!\\d)${[...digits].join('[\\s().+-]*')}(?!\\d)`, 'g'), ' … '), text.normalize('NFKC'));
}
