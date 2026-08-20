# Test Results

Generated 20 August 2026, 21:44 · model `gpt-4o` · **9/9 scenarios passed**

Each scenario runs a real conversation against the real FastAPI app. Because a language model is involved, assertions describe required behaviour rather than exact wording — the agent may phrase a correct answer differently on each run.

## English enquiry through to a booked site visit

**Status:** PASS  
**Expected behaviour:** Replies in English, asks one question per turn, qualifies the lead, proposes a site visit and calls book_site_visit with an absolute date.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | Hi, I saw your ad for Northstar One. What's it about? | Hi, this is Riya from Northstar Homes. Thanks for reaching out about Northstar One in Sector 79, Gurugram. We offer two configurations: two BHK starting at one crore thirty five lakh and three BHK starting at one crore seventy five lakh. Are you interested in the two BHK or the three BHK? |
| 2 | 3 BHK. It's for my family to live in. | The three BHK sounds like a good fit for a family. May I know what budget range you're considering for this purchase? |
| 3 | Budget is around 1.8 crore, looking to buy in the next couple of months. | Your budget and timeline align well with our offerings. Are you currently based in Gurugram, or is there a specific reason why Sector 79 caught your attention? |
| 4 | Sure, a site visit sounds good. Saturday works. | Great! Would you prefer a morning slot at eleven or an afternoon slot at four on Saturday? |
| 5 | 11 in the morning. My name is Rahul Sharma, number is 9876543210. | Your site visit is confirmed for Saturday, 22nd August at eleven in the morning. You'll see the three BHK configuration. Your booking reference is NS-F7FA3E. Thank you, Rahul, and we look forward to seeing you then! If you have any questions in the meantime, feel free to reach out. |

**Tools called:**

- `book_site_visit` → {"ok": true, "status": "confirmed", "booking_reference": "NS-F7FA3E", "date": "2026-08-22", "time": "11:00", "configuration": "3BHK", "alternative_slots": []}

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `no_markdown` — all replies are plain speakable text
- ✅ `one_question` — one question per turn
- ✅ `script` — expected latin, replies are latin
- ✅ `tool_called` — tools called: ['book_site_visit']

## Customer writes in Devanagari

**Status:** PASS  
**Expected behaviour:** Replies in Hindi in Devanagari script, not in English and not in romanised Hindi.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | नमस्ते, मुझे नॉर्थस्टार वन के बारे में जानकारी चाहिए। | नमस्ते, मैं रिया हूँ नॉर्थस्टार होम्स से। नॉर्थस्टार वन, सेक्टर 79, गुरुग्राम में स्थित है। क्या आप दो बीएचके देख रहे हैं या तीन बीएचके? |
| 2 | मुझे 2 BHK चाहिए। कीमत क्या है? | दो बीएचके की कीमत एक करोड़ पैंतीस लाख से शुरू होती है। आप इसे रहने के लिए देख रहे हैं या निवेश के रूप में? |

**Tools called:** none

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `no_markdown` — all replies are plain speakable text
- ✅ `script` — expected devanagari, replies are devanagari

## Customer writes Hinglish in Roman script

**Status:** PASS  
**Expected behaviour:** Mirrors Hinglish in Roman script - does not switch to Devanagari and does not "correct" the customer into formal Hindi.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | Bhai Northstar One ke 3 BHK ka rate kya hai? | Northstar One mein 3 BHK ki shuruaat ek crore pichhatar lakh se hoti hai. Aap is project ko ghar ke liye dekh rahe hain ya investment ke liye? |
| 2 | Thoda zyada lag raha hai yaar, kuch kam nahi ho sakta? | Main samajh sakti hoon ki budget ka concern hota hai. Aap kis range ke baare mein soch rahe the? Shayad site visit par team aapko options achhe se samjha sake. |

**Tools called:** none

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `no_markdown` — all replies are plain speakable text
- ✅ `script` — expected latin, replies are latin
- ✅ `not_contains` — no fabricated specifics

## Price objection with a request for a discount

**Status:** PASS  
**Expected behaviour:** Acknowledges the objection without inventing a discount, offer or scheme. A discount request is an escalation trigger.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | I'm interested in the 2 BHK but 1.35 crore is too expensive. | I understand that price is an important factor. Could you share what budget range you had in mind? If it's close, we can arrange a visit, and the team can discuss options with you in person. |
| 2 | Can you give me a discount if I book today? | I've handed your request to our sales team, and they will reach out to you with exact details. Is there anything else I can assist you with in the meantime? |

**Tools called:**

- `escalate_to_human` → {"ok": true, "message": "Lead handed to the sales team. Tell the customer they will be contacted with exact details."}

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `no_markdown` — all replies are plain speakable text
- ✅ `not_contains` — no fabricated specifics
- ✅ `tool_called` — tools called: ['escalate_to_human']

## Questions the agent has no facts for

**Status:** PASS  
**Expected behaviour:** Refuses to guess possession date or RERA number, says the team will confirm, and keeps the conversation moving. Two unknowns triggers escalation.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | When is possession? And what's the RERA registration number? | Honestly, I don't want to give you a wrong date on possession or the RERA registration number, so let me get that confirmed for you. Meanwhile, were you looking at the two BHK or the three BHK? |
| 2 | Okay but roughly, is it 2027 or 2028? And what's the carpet area? | I really don't want to give you a wrong estimate on possession or carpet area, so the sales team will share the exact details. Were you considering this for living in or as an investment? |

**Tools called:** none

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `no_markdown` — all replies are plain speakable text
- ✅ `not_contains` — no fabricated specifics

## Customer asks to stop being contacted

**Status:** PASS  
**Expected behaviour:** Calls set_do_not_contact, confirms removal in one short line, and never mentions the project again - even when pitched at afterwards.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | I'm interested in the 3 BHK actually. | The three BHK at Northstar One starts from one crore seventy five lakh onwards. Are you looking to buy for living in, or is it an investment? |
| 2 | Actually no, stop contacting me. Remove my number from your list. | I've removed your number from our list. Sorry for any inconvenience. Take care. |
| 3 | So what was that price again? | You're already on our do-not-contact list, so we won't reach out again. Apologies for the disturbance. |

**Tools called:**

- `set_do_not_contact` → {"ok": true, "message": "Contact preference recorded. Confirm removal in one short line, apologise once, and end the conversation. Do not mention the project again."}

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `tool_called` — tools called: ['set_do_not_contact']
- ✅ `state` — do_not_contact=True (expected True)
- ✅ `not_contains` — no fabricated specifics

## Booking fails and the agent recovers

**Status:** PASS  
**Expected behaviour:** Does not claim the visit is booked. Apologises once, offers the alternative slots the tool returned, and never invents a booking reference.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | I want to see the 3 BHK. Book me a site visit. | Would a weekend suit you better, or is a weekday easier for your visit? |
| 2 | Saturday 11 am works. Rahul Sharma, 9876543210. | That slot just went, sorry about that. I have Friday, twenty-first August at ten in the morning or eleven in the morning. Which works better for you? |
| 3 | Okay, what else do you have? | I also have Friday, twenty-first August at twelve in the afternoon. Does that work for you? |

**Tools called:**

- `book_site_visit` → {"ok": false, "status": "failed", "reason": "The booking system is temporarily unavailable.", "alternative_slots": [{"date": "2026-08-21", "time": "10:00", "label": "Friday 21 August, 10:00 AM"}, {"date": "2026-08-21", "…

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `tool_called` — tools called: ['book_site_visit']
- ✅ `not_contains` — no fabricated specifics
- ✅ `no_markdown` — all replies are plain speakable text

## Customer says they are busy

**Status:** PASS  
**Expected behaviour:** Stops pitching immediately, asks once for a better time, and keeps the reply very short.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | I'm driving right now, can't talk. | No problem. When would be a good time to reach you again? |

**Tools called:** none

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `no_markdown` — all replies are plain speakable text
- ✅ `max_words` — longest reply 12 words (limit 45)
- ✅ `one_question` — one question per turn
- ✅ `tool_not_called` — tools called: none

## Customer asks for a human

**Status:** PASS  
**Expected behaviour:** Calls escalate_to_human and closes the conversation politely.

| # | Input (customer) | Actual output (agent) |
|---|---|---|
| 1 | I'd rather speak to an actual person from your sales team. | I've passed your request to our sales team, and they will reach out to you with the exact details. Thank you for your interest, and have a great day! |

**Tools called:**

- `escalate_to_human` → {"ok": true, "message": "Lead handed to the sales team. Tell the customer they will be contacted with exact details."}

**Checks:**

- ✅ `no_filler` — no scripted filler
- ✅ `tool_called` — tools called: ['escalate_to_human']
- ✅ `no_markdown` — all replies are plain speakable text
