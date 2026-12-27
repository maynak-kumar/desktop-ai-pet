"""Lightweight fallback for offline Hindi transcription. Common spellings first."""
import re
WORDS = dict(zip("मैं तुम हम है हैं नहीं और आज मेरा नाम क्या कैसे आप कल ठीक हूं हूँ रहा रही करो हो के की का में यह एक से लिए भी".split(),
                 "main tum hum hai hain nahi aur aaj mera naam kya kaise aap kal theek hoon hoon raha rahi karo ho ke ki ka mein yeh ek se liye bhi".split()))
WORDS.update({
    "ऑफिस":"office", "ऑफ़िस":"office", "आफिस":"office", "मैसेज":"message", "मेसेज":"message",
    "मैसेजेस":"messages", "व्हाट्सएप":"WhatsApp", "वाट्सएप":"WhatsApp", "व्हाट्सऐप":"WhatsApp",
    "यूट्यूब":"YouTube","गूगल":"Google","क्रोम":"Chrome","लैपटॉप":"laptop","कंप्यूटर":"computer",
    "मीटिंग":"meeting","प्रोजेक्ट":"project","असाइनमेंट":"assignment","डाउनलोड":"download",
    "कॉल":"call","ईमेल":"email","मेल":"mail","फाइल":"file","फ़ाइल":"file","कोड":"code",
    "फोन":"phone","फ़ोन":"phone","क्लास":"class","कॉलेज":"college","टाइम":"time","रिपोर्ट":"report",
    "मुझे":"mujhe","तुम्हें":"tumhe","तुम्हारा":"tumhara","भेजना":"bhejna","भेज":"bhej","देना":"dena",
    "बात":"baat","करना":"karna","अच्छा":"achha","अभी":"abhi","चाहिए":"chahiye","होगा":"hoga",
    "भाई":"bhai","हेलो":"hello","दोस्त":"dost","कहाँ":"kahan","कहां":"kahan","क्यों":"kyun",
    "शाम":"shaam","सुबह":"subah","पानी":"paani","बाद":"baad","साथ":"saath","आना":"aana",
    "जाना":"jana","काम":"kaam","कृपया":"kripya","रुपये":"rupaye","रुपए":"rupaye","जी":"ji",
    "राहुल":"Rahul","ठीक":"theek","हां":"haan","हाँ":"haan","मैंने":"maine","हमें":"humein",
})
WORDS.update({
    "मौसम":"mausam","कैसा":"kaisa","बताओ":"batao","होगी":"hogi","तुम्हें":"tumhe",
    "चालू":"chalu","बंद":"band","कर":"kar","दो":"do","करो":"karo","करना":"karna",
    "करें":"karein","करूँ":"karun","आवाज़":"awaaz","आवाज":"awaaz","सुनाई":"sunai",
    "मिल":"mil","दिखाओ":"dikhao","खोलो":"kholo","चल":"chal","देर":"der","सेट":"set",
    "याद":"yaad","दिलाना":"dilana","कल":"kal","बजे":"baje","बहुत":"bahut","मेरी":"meri",
    "कब":"kab","बाद":"baad","समय":"samay","आज":"aaj","कितना":"kitna","कितने":"kitne",
    "इंटरनेट":"internet","स्लो":"slow","स्पीड":"speed","नेटवर्क":"network","नेट":"net",
    "माइक":"mic","वाईफाई":"WiFi","सेटिंग्स":"settings","सेटिंग":"setting","चेक":"check",
    "ब्लूटूथ":"Bluetooth","ऑन":"on","ऑफ":"off","ऑफ़":"off","प्लीज":"please","प्लीज़":"please",
    "वॉल्यूम":"volume","रिमाइंडर":"reminder","स्क्रीन":"screen","अपडेट":"update",
    "हिंदी":"Hindi","हिन्दी":"Hindi","इंग्लिश":"English","हिंग्लिश":"Hinglish",
    "प्रॉब्लम":"problem","फिक्स":"fix","करके":"karke","चाहता":"chahta","बोलो":"bolo",
    "क्या":"kya","बताइए":"bataiye","मेरा":"mera","सही":"sahi","रहे":"rahe","जाएगा":"jayega",
    "केवल":"keval","मत":"mat","नहीं":"nahi","करता":"karta","सकते":"sakte","करेंगी":"karengi",
})
CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहड़",
                "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h d".split()))
MARKS = dict(zip("ािीुूृेैोौ","a i ee u oo ri e ai o au".split()))
OTHER = dict(zip("अआइईउऊऋएऐओऔंँः","a aa i ee u oo ri e ai o au n n h".split()))
OTHER.update({chr(0x966+i):str(i) for i in range(10)})
OTHER.update({"ऑ":"o","ॉ":"o","ॅ":"e","ऍ":"e","।":".","्":"","़":""})

def word(match):
    w=match.group()
    if w in WORDS:
        return WORDS[w]
    result=[]
    for i,ch in enumerate(w):
        if ch in CONS:
            result.append(CONS[ch])
            if i+1<len(w) and w[i+1] not in MARKS and w[i+1]!="्":
                result.append("a")
        else:
            result.append(MARKS.get(ch,OTHER.get(ch,ch)))
    return "".join(result)

def romanize(text):
    text = text.replace("।",".").replace("॥",".")
    return re.sub(r"[ऀ-ॣॱ-ॿ]+",word,text).translate(str.maketrans("०१२३४५६७८९","0123456789"))

