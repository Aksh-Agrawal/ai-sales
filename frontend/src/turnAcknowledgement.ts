const TOOL_WAIT_MS = 800
const REPLY_WAIT_MS = 2400

const phrases = {
  reply: {
    en: ["I'm working on your answer.", "I'm putting your answer together."],
    hi: ['मैं आपका जवाब तैयार कर रही हूँ।', 'मैं आपके सवाल का जवाब सोच रही हूँ।'],
  },
  products: {
    en: ["I'll look for models that fit.", "I'm looking through the catalog for you."],
    hi: ['मैं आपके लिए सही मॉडल ढूँढती हूँ।', 'मैं कैटलॉग में आपके लिए विकल्प देख रही हूँ।'],
  },
  details: {
    en: ["I'll pull up the product details.", "I'm looking up the specs for that model."],
    hi: ['मैं उस मॉडल की जानकारी निकालती हूँ।', 'मैं देख रही हूँ कि उस मॉडल में क्या-क्या है।'],
  },
  stock: {
    en: ["I'll check what's in stock.", "I'm checking how many we have available."],
    hi: ['मैं देखती हूँ कि स्टॉक में क्या है।', 'मैं देख रही हूँ कि कितने पीस उपलब्ध हैं।'],
  },
  alternatives: {
    en: ["I'll see what else could work.", "I'm looking for another option for you."],
    hi: ['मैं देखती हूँ कि और कौन सा विकल्प ठीक रहेगा।', 'मैं आपके लिए दूसरा विकल्प ढूँढ रही हूँ।'],
  },
  related: {
    en: ["I'll look for something that goes with it.", "I'm looking up products that pair well with it."],
    hi: ['मैं देखती हूँ कि इसके साथ क्या अच्छा रहेगा।', 'मैं ऐसे प्रोडक्ट ढूँढ रही हूँ जो इसके साथ काम आएँ।'],
  },
  comparison: {
    en: ["I'll compare those models for you.", "I'm looking at how those options differ."],
    hi: ['मैं आपके लिए इन मॉडल की तुलना करती हूँ।', 'मैं देख रही हूँ कि इन विकल्पों में क्या फ़र्क है।'],
  },
  pricing: {
    en: ["I'm working out the total.", "I'll calculate the price for that quantity."],
    hi: ['मैं कुल दाम निकाल रही हूँ।', 'मैं इस मात्रा के लिए दाम निकालती हूँ।'],
  },
  discounts: {
    en: ["I'll see which discounts apply.", "I'm checking which quantities qualify for a discount."],
    hi: ['मैं देखती हूँ कि कौन सी छूट मिल सकती है।', 'मैं देख रही हूँ कि कितने पीस पर छूट मिलेगी।'],
  },
  policy: {
    en: ["I'll look up our policy on that.", "I'm pulling up the relevant policy."],
    hi: ['मैं इस बारे में हमारी पॉलिसी देखती हूँ।', 'मैं इससे जुड़ी पॉलिसी निकाल रही हूँ।'],
  },
  quotation: {
    en: ["I'm putting the quote together.", "I'll prepare your quote for review."],
    hi: ['मैं आपका कोटेशन तैयार कर रही हूँ।', 'मैं आपके देखने के लिए कोटेशन तैयार करती हूँ।'],
  },
  contact: {
    en: ["I'll get your contact details ready for review.", "I'm preparing the contact details you shared."],
    hi: ['मैं आपकी संपर्क जानकारी समीक्षा के लिए तैयार करती हूँ।', 'मैं आपकी दी हुई संपर्क जानकारी तैयार कर रही हूँ।'],
  },
}

type Topic = keyof typeof phrases

const toolTopics = new Map<string, Topic>([
  ['search_products', 'products'], ['get_product_details', 'details'], ['check_inventory', 'stock'],
  ['find_alternative_products', 'alternatives'], ['recommend_related_products', 'related'], ['compare_products', 'comparison'],
  ['calculate_quotation', 'pricing'], ['get_discount_rules', 'discounts'], ['get_next_discount_threshold', 'discounts'],
  ['get_business_policy', 'policy'], ['search_knowledge_base', 'policy'], ['retrieve_document_chunk', 'policy'],
  ['create_quotation', 'quotation'], ['create_customer', 'contact'],
])

export function createTurnAcknowledgementScheduler() {
  const nextVariant = new Map<Topic, number>()

  return function schedule(language: string, announce: (message: string) => void) {
    const locale = language.startsWith('hi') ? 'hi' : 'en'
    let activeTopic: Topic | undefined
    let toolWaitElapsed = false
    let settled = false

    function cancel() {
      settled = true
      globalThis.clearTimeout(toolTimer)
      globalThis.clearTimeout(replyTimer)
    }

    function speak(topic: Topic) {
      if (settled) return
      cancel()
      const options = phrases[topic][locale]
      const index = nextVariant.get(topic) ?? 0
      nextVariant.set(topic, (index + 1) % options.length)
      announce(options[index])
    }

    const toolTimer = globalThis.setTimeout(() => {
      toolWaitElapsed = true
      if (activeTopic) speak(activeTopic)
    }, TOOL_WAIT_MS)
    const replyTimer = globalThis.setTimeout(() => speak('reply'), REPLY_WAIT_MS)

    return {
      toolStarted(tool: string) {
        activeTopic = toolTopics.get(tool)
        if (toolWaitElapsed && activeTopic) speak(activeTopic)
      },
      toolFinished() { activeTopic = undefined },
      cancel,
    }
  }
}
