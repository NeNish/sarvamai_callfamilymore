// Tamil has exact words for relatives that English flattens into "aunt" or "brother".
// These sit beside a reply, so the listener knows who is meant.
// [how the word starts, endings that make it a different word, how to say it, who it is]
const KIN = {
  ta: [
    ["சித்தப்பா", "", "Chithappa", "father's younger brother, or the husband of mother's younger sister"],
    ["சித்தி", "", "Chithi", "mother's younger sister, or the wife of father's younger brother"],
    ["பெரியப்பா", "", "Periyappa", "father's elder brother, or the husband of mother's elder sister"],
    ["பெரியம்மா", "", "Periyamma", "mother's elder sister, or the wife of father's elder brother"],
    ["அத்தை", "", "Athai", "father's sister, or the wife of mother's brother"],
    ["மாமா", "", "Mama", "mother's brother, or the husband of father's sister"],
    ["மாமி", "யார்", "Mami", "the wife of mother's brother"],
    ["அண்ணி", "", "Anni", "elder brother's wife"],
    ["அண்ணா", "மலை|ந்", "Anna", "elder brother"],
    ["அண்ணன்", "", "Annan", "elder brother"],
    ["அக்கா", "", "Akka", "elder sister"],
    ["தம்பி", "", "Thambi", "younger brother"],
    ["தங்கச்சி", "", "Thangachi", "younger sister"],
  ],
};

function familyWords(text, language) {
  return (KIN[language] || []).filter(([word, not]) =>
    new RegExp(`(^|[^\\u0B80-\\u0BFF])${word}${not ? `(?!${not})` : ""}`).test(text));
}
