export const copy = {
  en: {
    language: "Interface language",
    local: "Local connection ready",
    checking: "Checking the local connection…",
    offline: "Backend unavailable",
    title: "Check the offer.",
    intro: "Put the advertised promise beside its terms and see what they mean for you.",
    examples: "Load a public example",
    exampleName: { storytel: "Vivacom · Storytel", uchase: "A1 · Ucha.se" },
    sourceName: { advertisement: "Advertisement", terms: "Terms" },
    sourceTitle: { advertisement: "What was advertised", terms: "What the terms say" },
    placeholder: {
      advertisement: "Paste the offer or promotional wording…",
      terms: "Paste the conditions for the same offer…",
    },
    viewSource: "View original",
    checked: "Verified Nov 27, 2026",
    archived: "Past campaign · ended Oct 31, 2026",
    scope: "Use excerpts for the same plan. Bulgarian and English text are supported.",
    personalRules: "My terms",
    selectedRules: (count) => count === 1 ? "1 rule selected" : count + " rules selected",
    currencyUnit: "€/month",
    noRecurring: "No recurring charge after the promotion",
    useCap: "Maximum monthly add-on price",
    capLabel: "Maximum monthly price in euros",
    invalidCap: "Enter an amount from €0 to €10,000, with up to two decimal places.",
    emptyInputs: "Paste an excerpt or load a public example.",
    run: "Check the evidence",
    running: "Checking…",
    requestFailed: "The check failed. Make sure the local API is running, then try again.",
    restartBackend: "Restart the local API to use the updated comparison.",
    findings: "Finding",
    checks: "Your rules",
    noExcerpt: "No relevant excerpt found.",
    highlight: "Highlight in the input",
    statuses: { meets: "Meets your rule", conflicts: "Conflicts with your rule", insufficient_evidence: "Insufficient evidence" },
    kinds: {
      matches: "The price matches",
      qualification: "The terms add a condition",
      contradiction: "The prices conflict",
      insufficient_evidence: "Insufficient evidence",
    },
    reasons: {
      different_scope: "The excerpts appear to cover different plans or promotional periods.",
      missing_claim: "The ad excerpt does not identify a promotion for this add-on.",
      unclear_billing: "The wording allows more than one billing outcome. Paste the applicable pricing terms.",
      different_price: "The ad and the terms describe different charges after the promotion.",
      missing_terms: "The terms excerpt does not establish a monthly price or show that the add-on ends.",
      automatic_end: "The terms say the add-on ends automatically after the promotion.",
      no_charge: "The terms say there is no recurring add-on charge after the promotion.",
      monthly_charge: "The terms give a monthly add-on price after the promotion.",
    },
    advertisedPrice: "Advertised monthly charge",
    termsPrice: "Monthly charge under the terms",
    yourLimit: "Your limit",
    nextStep: "What to ask for",
    prepare: "Prepare an editable request",
    draftLabel: "Your request",
    copy: "Copy request",
    copied: "Request copied.",
    copyManually: "Copy the selected text with Ctrl+C.",
    requestGreeting: "Hello,",
    questions: {
      different_price: "Please confirm which monthly price applies after the promotion and point me to the current wording.",
      automatic_end: "Please confirm whether the add-on ends automatically and whether continuing on a paid plan requires a separate choice.",
      no_charge: "Please confirm that there is no recurring add-on charge after the promotion.",
      monthly_charge: "Please confirm the exact monthly charge and whether I can opt in before billing begins.",
      default: "Please confirm the charge after the promotion, whether the add-on ends automatically, and how I can decline paid continuation.",
    },
    closing: "Thank you.",
  },
  bg: {
    language: "Език на интерфейса",
    local: "Локалната връзка работи",
    checking: "Проверяваме локалната връзка…",
    offline: "Няма връзка със сървъра",
    title: "Провери офертата.",
    intro: "Сравни рекламното обещание с условията и виж какво означават за теб.",
    examples: "Зареди публичен пример",
    exampleName: { storytel: "Vivacom · Storytel", uchase: "A1 · Уча.се" },
    sourceName: { advertisement: "Реклама", terms: "Условия" },
    sourceTitle: { advertisement: "Какво обещава рекламата", terms: "Какво пише в условията" },
    placeholder: {
      advertisement: "Постави рекламния текст или промоционалното обещание…",
      terms: "Постави условията за същата оферта…",
    },
    viewSource: "Виж оригинала",
    checked: "Проверено на 27.11.2026 г.",
    archived: "Минала кампания · приключила на 31.10.2026 г.",
    scope: "Използвай откъси за един и същ план. Поддържаме български и английски текст.",
    personalRules: "Моите условия",
    selectedRules: (count) => count === 1 ? "Избрано е 1 правило" : "Избрани правила: " + count,
    currencyUnit: "€/месец",
    noRecurring: "Без месечна такса след промоцията",
    useCap: "Максимална месечна цена за добавката",
    capLabel: "Максимална месечна цена в евро",
    invalidCap: "Въведи сума от 0 до 10 000 евро с най-много два знака след запетаята.",
    emptyInputs: "Постави откъс или зареди публичен пример.",
    run: "Провери доказателствата",
    running: "Проверяваме…",
    requestFailed: "Проверката не успя. Увери се, че локалният сървър работи, и опитай отново.",
    restartBackend: "Рестартирай локалния сървър, за да използваш обновената проверка.",
    findings: "Резултат",
    checks: "Твоите правила",
    noExcerpt: "Няма подходящ откъс.",
    highlight: "Покажи в поставения текст",
    statuses: { meets: "Спазва правилото ти", conflicts: "Нарушава правилото ти", insufficient_evidence: "Недостатъчно данни" },
    kinds: {
      matches: "Цената съвпада",
      qualification: "Условията добавят уточнение",
      contradiction: "Цените си противоречат",
      insufficient_evidence: "Недостатъчно данни",
    },
    reasons: {
      different_scope: "Откъсите изглежда се отнасят за различни планове или промоционални срокове.",
      missing_claim: "Рекламният откъс не посочва промоция за тази добавка.",
      unclear_billing: "Текстът допуска различни начисления. Постави точните условия за избрания план.",
      different_price: "Рекламата и условията описват различни такси след промоцията.",
      missing_terms: "Откъсът не посочва месечна цена и не изяснява дали добавката спира.",
      automatic_end: "Според условията добавката спира автоматично след промоцията.",
      no_charge: "Според условията няма месечна такса за добавката след промоцията.",
      monthly_charge: "Според условията след промоцията има месечна такса за добавката.",
    },
    advertisedPrice: "Месечна цена в рекламата",
    termsPrice: "Месечна цена в условията",
    yourLimit: "Твоят лимит",
    nextStep: "Какво да попиташ",
    prepare: "Подготви запитване",
    draftLabel: "Твоето запитване",
    copy: "Копирай запитването",
    copied: "Запитването е копирано.",
    copyManually: "Копирай маркирания текст с Ctrl+C.",
    requestGreeting: "Здравейте,",
    questions: {
      different_price: "Моля, потвърдете коя месечна цена важи след промоцията и ме насочете към актуалните условия.",
      automatic_end: "Моля, потвърдете дали добавката спира автоматично и дали за платено продължаване е необходимо отделно съгласие.",
      no_charge: "Моля, потвърдете, че няма месечна такса за добавката след промоцията.",
      monthly_charge: "Моля, потвърдете точната месечна такса и дали мога да избера да продължа, преди да бъде начислена.",
      default: "Моля, потвърдете таксата след промоцията, дали добавката спира автоматично и как мога да откажа платено продължаване.",
    },
    closing: "Благодаря.",
  },
};

export function formatEuro(amount, language) {
  return new Intl.NumberFormat(language === "bg" ? "bg-BG" : "en-IE", {
    style: "currency",
    currency: "EUR",
  }).format(Number(amount));
}

export function quoteLanguage(quote) {
  return /\p{Script=Cyrillic}/u.test(quote) ? "bg" : "en";
}

export function prepareRequest(comparison, example, language) {
  const text = copy[language];
  const paragraphs = [text.requestGreeting, text.questions[comparison.reason] ?? text.questions.default];
  for (const source of ["advertisement", "terms"]) {
    const excerpts = comparison[source].map((item) => "“" + item.quote + "”");
    if (excerpts.length === 0) continue;
    const sourceLink = example?.[source]?.url;
    if (sourceLink) excerpts.push(sourceLink);
    paragraphs.push([text.sourceName[source], ...excerpts].join("\n"));
  }
  paragraphs.push(text.closing);
  return paragraphs.join("\n\n");
}
