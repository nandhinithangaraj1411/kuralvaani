"""Stateless conversation engine.

The browser owns the conversation state. Every request carries it in; we
return the next state plus what to say (`segments`) and how to listen next.
The only server-side memory is the mock grievance store.
"""

from __future__ import annotations

import copy
import json
import random
import re
import time
from datetime import date, timedelta
from pathlib import Path

from . import intent as nlu

DATA = json.loads((Path(__file__).parent / "mock_data.json").read_text(encoding="utf-8"))
GRIEVANCES: list[dict] = []  # in-memory, resets on restart
SMS_OUTBOX: list[dict] = []  # mock "sent to your phone" messages, resets on restart

LOW_CONFIDENCE = 0.4
LANGS = ("hi", "ta", "en")
LISTEN_LANG = {"hi": "hi-IN", "ta": "ta-IN", "en": "en-IN"}

TEXT = {
    "hi": {
        "greeting": "नमस्ते, मैं कुरलवाणी हूँ। आप अपनी पेंशन के बारे में पूछ सकते हैं, जान सकते हैं कि आपको कौन सी सरकारी मदद मिल सकती है, या शिकायत दर्ज करके उसकी स्थिति जान सकते हैं। बताइए, मैं क्या मदद करूँ?",
        "hub_prompt": "आपको क्या चाहिए? पेंशन, योजना या शिकायत बोलिए, या किसी डिब्बे को छूइए।",
        "ask_intent": "बताइए, मैं आपकी क्या मदद करूँ? पेंशन के बारे में, आपको कौन सी योजना मिल सकती है, या कोई शिकायत?",
        "unclear": "माफ़ कीजिए, मैं समझ नहीं पाई। आपको पेंशन की मदद चाहिए, जानना है कि आपको क्या मिल सकता है, या कोई शिकायत है? 'पेंशन', 'योजना' या 'शिकायत' बोलिए।",
        "simple_pension_q": "क्या आपका सवाल पेंशन के बारे में है? हाँ या ना बोलिए।",
        "simple_elig_q": "क्या आप जानना चाहते हैं कि आपको कौन सी सरकारी मदद मिल सकती है? हाँ या ना बोलिए।",
        "ask_id": "ठीक है। अपनी पेंशन आईडी या मोबाइल नंबर बोलिए।",
        "id_missing": "मुझे कोई नंबर सुनाई नहीं दिया। कृपया अपनी पेंशन आईडी या मोबाइल नंबर बोलिए।",
        "id_retry": "ठीक है, फिर से बोलिए। चाहें तो एक-एक अंक धीरे-धीरे बोलिए, और आख़िर में 'बस' बोलिए।",
        "digit_first": "एक-एक अंक धीरे-धीरे बोलिए। पूरा होने पर 'बस' बोलिए।",
        "digit_progress": "अब तक: {digits}। अगला अंक बोलिए, या 'बस' बोलिए।",
        "digit_short": "नंबर अभी छोटा है। कम से कम चार अंक बोलिए।",
        "confirm_id": "मैंने सुना {digits}। क्या यह सही है? हाँ या ना बोलिए।",
        "not_found": "{digits} नंबर पर कोई पेंशन रिकॉर्ड नहीं मिला। कृपया नंबर फिर से बोलिए।",
        "status_ok": "{status}।",
        "offer_fix": "{status}, क्योंकि {reason}। क्या मैं आपके {fix} की अर्ज़ी दर्ज कर दूँ? हाँ या ना बोलिए।",
        "offer_fix_q": "क्या मैं आपके {fix} की अर्ज़ी दर्ज कर दूँ? हाँ या ना बोलिए।",
        "status_reason": "{status}, क्योंकि {reason}।",
        "stakes": "इसका मतलब है हर महीने {monthly} रुपये आप तक नहीं पहुँच रहे, अब तक लगभग {pending} रुपये रुके हुए हैं। अगर {deadline} तक आपका {fix} जमा नहीं हुआ, तो पेंशन रुकी ही रहेगी।",
        "filed": "हो गया। आपकी अर्ज़ी दर्ज हो गई है। आपका शिकायत नंबर है: {ref}।",
        "not_filed": "ठीक है, मैंने कुछ भी दर्ज नहीं किया।",
        "follow_up": "एक फ़ील्ड अधिकारी 3 दिन के अंदर आपके रजिस्टर्ड नंबर पर फ़ोन करेंगे, और मैं आख़िरी तारीख़ से 2 दिन पहले, {remind} को, आपको याद दिला दूँगी।",
        "follow_up_nodate": "एक फ़ील्ड अधिकारी 3 दिन के अंदर आपके रजिस्टर्ड नंबर पर फ़ोन करेंगे।",
        "ask_name": "रिपोर्ट बनाने के लिए मुझे कुछ जानकारी चाहिए। आपका नाम क्या है?",
        "name_missing": "मुझे आपका नाम समझ नहीं आया। कृपया सिर्फ़ अपना नाम बोलिए।",
        "confirm_name": "मैंने सुना {name}। क्या यह सही है? हाँ या ना बोलिए।",
        "name_retry": "ठीक है, कृपया अपना नाम फिर से धीरे-धीरे बोलिए।",
        "ask_gender": "आप पुरुष हैं या महिला? आप 'अन्य' भी बोल सकते हैं।",
        "gender_missing": "कृपया 'पुरुष', 'महिला' या 'अन्य' बोलिए।",
        "report_ready": "धन्यवाद, {name}। आपकी रिपोर्ट तैयार है। प्रिंट की खिड़की खुलेगी, उसे रखने के लिए 'Save as PDF' चुनिए।",
        "nearest": "आप ख़ुद भी जा सकते हैं। सबसे नज़दीकी केंद्र {street} पर {name} है, {km} किलोमीटर दूर, {hours} तक खुला रहता है। क्या मैं पता आपके फ़ोन पर भेज दूँ? हाँ या ना बोलिए।",
        "nearest_q": "क्या मैं {name} का पता आपके फ़ोन पर भेज दूँ? हाँ या ना बोलिए।",
        "address_sent": "ठीक है, मैंने पता {last4} पर ख़त्म होने वाले आपके मोबाइल नंबर पर भेज दिया है।",
        "address_not_sent": "ठीक है, मैं पता नहीं भेज रही हूँ।",
        "ask_age": "ठीक है। आपकी उम्र कितनी है?",
        "age_missing": "मुझे उम्र समझ नहीं आई। कृपया अपनी उम्र बोलिए, जैसे 'पैंसठ'।",
        "age_retry": "ठीक है, अपनी उम्र फिर से बोलिए।",
        "confirm_age": "मैंने सुना {age} साल। क्या यह सही है? हाँ या ना बोलिए।",
        "simple_age60": "क्या आपकी उम्र साठ साल या उससे ज़्यादा है? हाँ या ना बोलिए।",
        "ask_widow": "क्या आप विधवा हैं? हाँ या ना बोलिए।",
        "ask_land": "क्या आपके नाम पर खेती की ज़मीन है? हाँ या ना बोलिए।",
        "ask_income": "क्या आपका परिवार कम आमदनी वाला है, जैसे बीपीएल या अंत्योदय राशन कार्ड वाला? हाँ या ना बोलिए।",
        "ask_disability": "क्या आप दिव्यांग हैं, यानी आपको कोई विकलांगता है? हाँ या ना बोलिए।",
        "ask_pregnant": "क्या आप अभी गर्भवती हैं? हाँ या ना बोलिए।",
        "simple_female": "क्या आप महिला हैं? हाँ या ना बोलिए।",
        "ask_ref": "ठीक है। अपनी शिकायत या आवेदन का नंबर बोलिए।",
        "complaint_which": "क्या आप नई शिकायत दर्ज करना चाहते हैं, या पहले की शिकायत की स्थिति जानना चाहते हैं? 'नई' बोलिए, या 'चेक' बोलिए।",
        "complaint_text": "आपकी शिकायत किस बारे में है? एक-दो वाक्यों में बताइए।",
        "confirm_complaint": "मैंने सुना: {text}। क्या मैं इसे दर्ज कर दूँ? हाँ या ना बोलिए।",
        "complaint_retry": "ठीक है, अपनी शिकायत फिर से बताइए।",
        "complaint_filed": "हो गया। आपकी शिकायत दर्ज हो गई है। आपका शिकायत नंबर है: {ref}। इसे संभाल कर रखिए। स्थिति जानने के लिए कभी भी यह नंबर बोलिए।",
        "ref_missing": "मुझे कोई नंबर सुनाई नहीं दिया। कृपया अपनी शिकायत या आवेदन का नंबर बोलिए।",
        "track_found": "शिकायत नंबर {ref}, {title}। {status} {next}",
        "ref_not_found": "{digits} नंबर की कोई शिकायत नहीं मिली। कृपया नंबर फिर से बोलिए।",
        "ref_not_found_final": "{digits} नंबर अब भी नहीं मिला। कृपया अपनी रसीद या एसएमएस में नंबर देखिए, या नज़दीकी जन सेवा केंद्र पर पूछिए।",
        "schemes_intro": "अच्छी ख़बर। आप इन {n} योजनाओं के लिए आवेदन कर सकते हैं।",
        "schemes_intro_one": "अच्छी ख़बर। आप इस एक योजना के लिए आवेदन कर सकते हैं।",
        "scheme_line": "{i}. {name}। {how}",
        "scheme_only": "{name}। {how}",
        "no_schemes": "माफ़ कीजिए, आपके जवाबों के हिसाब से अभी इनमें से कोई योजना आप पर लागू नहीं होती। चिंता मत कीजिए, अपने नज़दीकी जन सेवा केंद्र पर दूसरी मदद के बारे में ज़रूर पूछिए।",
        "offer_apply": "क्या मैं {name} के लिए आपका आवेदन दर्ज कर दूँ? हाँ या ना बोलिए।",
        "applied": "हो गया। {name} के लिए आपका आवेदन दर्ज हो गया है। आपका नंबर है: {ref}।",
        "anything_else": "क्या और कोई मदद चाहिए? हाँ या ना बोलिए।",
        "goodbye": "धन्यवाद। अपना ध्यान रखिए। फिर से बात करनी हो तो बड़ा बटन दबाइए।",
        "noisy": "माफ़ कीजिए, आवाज़ साफ़ नहीं आई। कृपया धीरे-धीरे फिर से बोलिए।",
        "yesno_missing": "कृपया सिर्फ़ हाँ या ना बोलिए।",
        "simple_switch": "अब मैं आसान सवाल पूछूँगी। बस हाँ या ना बोलिए।",
        "lang_q": "तमिल में या हिंदी में?",
        "lang_locked": "ठीक है, हम हिंदी में बात करेंगे।",
    },
    "ta": {
        "greeting": "வணக்கம், நான் குரல்வாணி. உங்கள் ஓய்வூதியம் பற்றி கேட்கலாம், உங்களுக்கு என்ன அரசு உதவி கிடைக்கும் என்று தெரிந்துகொள்ளலாம், அல்லது புகார் பதிவு செய்து அதன் நிலையைப் பார்க்கலாம். சொல்லுங்கள், நான் எப்படி உதவலாம்?",
        "hub_prompt": "உங்களுக்கு என்ன வேண்டும்? ஓய்வூதியம், திட்டம் அல்லது புகார் என்று சொல்லுங்கள், அல்லது ஒரு பெட்டியைத் தொடுங்கள்.",
        "ask_intent": "சொல்லுங்கள், நான் எப்படி உதவலாம்? ஓய்வூதியம் பற்றியா, உங்களுக்கு என்ன திட்டம் கிடைக்கும் என்றா, அல்லது புகார் பற்றியா?",
        "unclear": "மன்னிக்கவும், எனக்குப் புரியவில்லை. ஓய்வூதிய உதவி வேண்டுமா, உங்களுக்கு என்ன கிடைக்கும் என்று தெரிய வேண்டுமா, அல்லது புகார் இருக்கிறதா? 'பென்ஷன்', 'திட்டம்' அல்லது 'புகார்' என்று சொல்லுங்கள்.",
        "simple_pension_q": "உங்கள் கேள்வி ஓய்வூதியம் பற்றியதா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "simple_elig_q": "உங்களுக்கு என்ன அரசு உதவி கிடைக்கும் என்று தெரிய வேண்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "ask_id": "சரி. உங்கள் பென்ஷன் எண் அல்லது மொபைல் எண்ணைச் சொல்லுங்கள்.",
        "id_missing": "எனக்கு எந்த எண்ணும் கேட்கவில்லை. உங்கள் பென்ஷன் எண் அல்லது மொபைல் எண்ணைச் சொல்லுங்கள்.",
        "id_retry": "சரி, மீண்டும் சொல்லுங்கள். வேண்டுமானால் ஒவ்வொரு எண்ணாக மெதுவாகச் சொல்லி, கடைசியில் 'போதும்' என்று சொல்லுங்கள்.",
        "digit_first": "ஒவ்வொரு எண்ணாக மெதுவாகச் சொல்லுங்கள். முடிந்ததும் 'போதும்' என்று சொல்லுங்கள்.",
        "digit_progress": "இதுவரை: {digits}. அடுத்த எண்ணைச் சொல்லுங்கள், அல்லது 'போதும்' என்று சொல்லுங்கள்.",
        "digit_short": "எண் இன்னும் சிறியதாக உள்ளது. குறைந்தது நான்கு எண்கள் சொல்லுங்கள்.",
        "confirm_id": "நான் கேட்டது {digits}. இது சரியா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "not_found": "{digits} எண்ணுக்கு எந்த பென்ஷன் பதிவும் கிடைக்கவில்லை. எண்ணை மீண்டும் சொல்லுங்கள்.",
        "status_ok": "{status}.",
        "offer_fix": "{status}, ஏனென்றால் {reason}. உங்கள் {fix} விண்ணப்பத்தை நான் பதிவு செய்யட்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "offer_fix_q": "உங்கள் {fix} விண்ணப்பத்தை நான் பதிவு செய்யட்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "status_reason": "{status}, ஏனென்றால் {reason}.",
        "stakes": "அதாவது ஒவ்வொரு மாதமும் {monthly} ரூபாய் உங்களுக்கு வந்து சேரவில்லை, இதுவரை சுமார் {pending} ரூபாய் நிலுவையில் உள்ளது. {deadline}க்குள் உங்கள் {fix} சமர்ப்பிக்கப்படாவிட்டால், ஓய்வூதியம் நிறுத்தப்பட்டே இருக்கும்.",
        "filed": "முடிந்தது. உங்கள் விண்ணப்பம் பதிவு செய்யப்பட்டது. உங்கள் புகார் எண்: {ref}.",
        "not_filed": "சரி, நான் எதையும் பதிவு செய்யவில்லை.",
        "follow_up": "ஒரு களப் பணியாளர் 3 நாட்களுக்குள் உங்கள் பதிவு செய்த எண்ணுக்கு அழைப்பார். கடைசி தேதிக்கு 2 நாள் முன்பு, {remind} அன்று, நான் உங்களுக்கு நினைவூட்டுவேன்.",
        "follow_up_nodate": "ஒரு களப் பணியாளர் 3 நாட்களுக்குள் உங்கள் பதிவு செய்த எண்ணுக்கு அழைப்பார்.",
        "ask_name": "அறிக்கை தயாரிக்க சில விவரங்கள் தேவை. உங்கள் பெயர் என்ன?",
        "name_missing": "உங்கள் பெயர் புரியவில்லை. தயவுசெய்து உங்கள் பெயரை மட்டும் சொல்லுங்கள்.",
        "confirm_name": "நான் கேட்டது {name}. இது சரியா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "name_retry": "சரி, உங்கள் பெயரை மீண்டும் மெதுவாகச் சொல்லுங்கள்.",
        "ask_gender": "நீங்கள் ஆண், பெண், அல்லது மற்றவை? ஒன்றைச் சொல்லுங்கள்.",
        "gender_missing": "தயவுசெய்து 'ஆண்', 'பெண்' அல்லது 'மற்றவை' என்று சொல்லுங்கள்.",
        "report_ready": "நன்றி, {name}. உங்கள் அறிக்கை தயார். அச்சு சாளரம் திறக்கும், சேமிக்க 'Save as PDF' என்பதைத் தேர்ந்தெடுங்கள்.",
        "nearest": "நீங்கள் நேரிலும் செல்லலாம். அருகிலுள்ள மையம் {street}யில் உள்ள {name}, {km} கிலோமீட்டர் தொலைவில், {hours} வரை திறந்திருக்கும். முகவரியை உங்கள் தொலைபேசிக்கு அனுப்பட்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "nearest_q": "{name} முகவரியை உங்கள் தொலைபேசிக்கு அனுப்பட்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "address_sent": "சரி, {last4} என்று முடியும் உங்கள் மொபைல் எண்ணுக்கு முகவரியை அனுப்பிவிட்டேன்.",
        "address_not_sent": "சரி, நான் முகவரியை அனுப்பவில்லை.",
        "ask_age": "சரி. உங்கள் வயது என்ன?",
        "age_missing": "வயது புரியவில்லை. உங்கள் வயதைச் சொல்லுங்கள், உதாரணமாக 'அறுபத்தி ஐந்து'.",
        "age_retry": "சரி, உங்கள் வயதை மீண்டும் சொல்லுங்கள்.",
        "confirm_age": "நான் கேட்டது {age} வயது. இது சரியா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "simple_age60": "உங்கள் வயது அறுபது அல்லது அதற்கு மேலா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "ask_widow": "நீங்கள் கணவரை இழந்தவரா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "ask_land": "உங்கள் பெயரில் விவசாய நிலம் இருக்கிறதா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "ask_income": "உங்கள் குடும்பம் குறைந்த வருமானக் குடும்பமா, உதாரணமாக வறுமைக் கோட்டு அல்லது அந்தியோதயா ரேஷன் அட்டை உள்ளதா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "ask_disability": "நீங்கள் மாற்றுத்திறனாளியா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "ask_pregnant": "நீங்கள் இப்போது கர்ப்பமாக இருக்கிறீர்களா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "simple_female": "நீங்கள் பெண்ணா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "ask_ref": "சரி. உங்கள் புகார் அல்லது விண்ணப்ப எண்ணைச் சொல்லுங்கள்.",
        "complaint_which": "புதிய புகார் பதிவு செய்ய வேண்டுமா, அல்லது முன்பு செய்த புகாரின் நிலையைப் பார்க்க வேண்டுமா? 'புதிய' அல்லது 'நிலை' என்று சொல்லுங்கள்.",
        "complaint_text": "உங்கள் புகார் எதைப் பற்றியது? ஒன்றிரண்டு வாக்கியங்களில் சொல்லுங்கள்.",
        "confirm_complaint": "நான் கேட்டது: {text}. இதைப் பதிவு செய்யட்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "complaint_retry": "சரி, உங்கள் புகாரை மீண்டும் சொல்லுங்கள்.",
        "complaint_filed": "முடிந்தது. உங்கள் புகார் பதிவு செய்யப்பட்டது. உங்கள் புகார் எண்: {ref}. இதைப் பத்திரமாக வைத்திருங்கள். நிலையைத் தெரிந்துகொள்ள எப்போது வேண்டுமானாலும் இந்த எண்ணைச் சொல்லுங்கள்.",
        "ref_missing": "எனக்கு எந்த எண்ணும் கேட்கவில்லை. உங்கள் புகார் அல்லது விண்ணப்ப எண்ணைச் சொல்லுங்கள்.",
        "track_found": "புகார் எண் {ref}, {title}. {status} {next}",
        "ref_not_found": "{digits} எண்ணுக்கு எந்தப் புகாரும் கிடைக்கவில்லை. எண்ணை மீண்டும் சொல்லுங்கள்.",
        "ref_not_found_final": "{digits} எண் இன்னும் கிடைக்கவில்லை. உங்கள் ரசீது அல்லது எஸ்எம்எஸ்-இல் உள்ள எண்ணைப் பாருங்கள், அல்லது அருகிலுள்ள இ-சேவை மையத்தில் கேளுங்கள்.",
        "schemes_intro": "நல்ல செய்தி. நீங்கள் இந்த {n} திட்டங்களுக்கு விண்ணப்பிக்கலாம்.",
        "schemes_intro_one": "நல்ல செய்தி. நீங்கள் இந்த ஒரு திட்டத்திற்கு விண்ணப்பிக்கலாம்.",
        "scheme_line": "{i}. {name}. {how}",
        "scheme_only": "{name}. {how}",
        "no_schemes": "மன்னிக்கவும், உங்கள் பதில்களின்படி இப்போது இந்தத் திட்டங்கள் எதுவும் உங்களுக்குப் பொருந்தவில்லை. கவலைப்பட வேண்டாம், அருகிலுள்ள இ-சேவை மையத்தில் வேறு உதவிகள் பற்றி கேளுங்கள்.",
        "offer_apply": "{name} திட்டத்திற்கு உங்கள் விண்ணப்பத்தைப் பதிவு செய்யட்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "applied": "முடிந்தது. {name} திட்டத்திற்கான உங்கள் விண்ணப்பம் பதிவு செய்யப்பட்டது. உங்கள் எண்: {ref}.",
        "anything_else": "வேறு ஏதாவது உதவி வேண்டுமா? ஆமாம் அல்லது இல்லை சொல்லுங்கள்.",
        "goodbye": "நன்றி. உடம்பைப் பார்த்துக்கொள்ளுங்கள். மீண்டும் பேச பெரிய பொத்தானை அழுத்துங்கள்.",
        "noisy": "மன்னிக்கவும், சத்தமாக இருந்தது. தயவுசெய்து மெதுவாக மீண்டும் சொல்லுங்கள்.",
        "yesno_missing": "தயவுசெய்து ஆமாம் அல்லது இல்லை என்று மட்டும் சொல்லுங்கள்.",
        "simple_switch": "இனி நான் எளிய கேள்விகள் கேட்கிறேன். ஆமாம் அல்லது இல்லை என்று மட்டும் சொல்லுங்கள்.",
        "lang_q": "தமிழ்-ல இல்ல ஹிந்தி-ல?",
        "lang_locked": "சரி, நாம் தமிழில் பேசலாம்.",
    },
    "en": {
        "greeting": "Hello, I am KuralVaani. You can ask about your pension, find out what government help you can get, or file and check a complaint. How can I help you?",
        "hub_prompt": "What do you need? Say pension, schemes, or complaint, or touch a box.",
        "ask_intent": "Tell me, how can I help you? Is it about your pension, which schemes you can get, or a complaint?",
        "unclear": "Sorry, I did not understand. Do you need help with your pension, do you want to know what you can claim, or is it a complaint? Say 'pension', 'schemes', or 'complaint'.",
        "simple_pension_q": "Is your question about your pension? Please say yes or no.",
        "simple_elig_q": "Do you want to know what government help you can get? Please say yes or no.",
        "ask_id": "Okay. Please say your pension ID or mobile number.",
        "id_missing": "I did not hear a number. Please say your pension ID or mobile number.",
        "id_retry": "Okay, please say it again. If you like, say one digit at a time slowly, and say 'done' at the end.",
        "digit_first": "Please say one digit at a time, slowly. Say 'done' when you finish.",
        "digit_progress": "So far: {digits}. Say the next digit, or say 'done'.",
        "digit_short": "That number is too short. Please say at least four digits.",
        "confirm_id": "I heard {digits}. Is that right? Please say yes or no.",
        "not_found": "I could not find a pension record for {digits}. Please say the number again.",
        "status_ok": "{status}.",
        "offer_fix": "{status}, because {reason}. Shall I file your {fix} request for you? Please say yes or no.",
        "offer_fix_q": "Shall I file your {fix} request for you? Please say yes or no.",
        "status_reason": "{status}, because {reason}.",
        "stakes": "That is {monthly} rupees not reaching you each month, about {pending} held up so far. If your {fix} is not submitted by {deadline}, it stays stopped.",
        "filed": "Done. Your request has been filed. Your complaint number is: {ref}.",
        "not_filed": "Okay, I have not filed anything.",
        "follow_up": "A field officer will call your registered number within 3 days, and I will remind you 2 days before the deadline, on {remind}.",
        "follow_up_nodate": "A field officer will call your registered number within 3 days.",
        "ask_name": "To make your report, I need a few details. What is your name?",
        "name_missing": "I did not catch your name. Please say just your name.",
        "confirm_name": "I heard {name}. Is that right? Please say yes or no.",
        "name_retry": "Okay, please say your name again, slowly.",
        "ask_gender": "Are you a man or a woman? You can also say 'other'.",
        "gender_missing": "Please say man, woman, or other.",
        "report_ready": "Thank you, {name}. Your report is ready. A print window will open. Choose 'Save as PDF' to keep it.",
        "nearest": "You can also go in person. The nearest centre is the {name} on {street}, {km} kilometres away, open until {hours}. Shall I send the address to your phone? Please say yes or no.",
        "nearest_q": "Shall I send the address of the {name} to your phone? Please say yes or no.",
        "address_sent": "Okay, I have sent the address to your mobile number ending in {last4}.",
        "address_not_sent": "Okay, I will not send the address.",
        "ask_age": "Okay. What is your age?",
        "age_missing": "I did not understand your age. Please say your age, for example 'sixty five'.",
        "age_retry": "Okay, please say your age again.",
        "confirm_age": "I heard {age} years. Is that right? Please say yes or no.",
        "simple_age60": "Are you sixty years old or more? Please say yes or no.",
        "ask_widow": "Are you a widow? Please say yes or no.",
        "ask_land": "Do you own farmland in your name? Please say yes or no.",
        "ask_income": "Is your family a low-income household, for example with a BPL or Antyodaya ration card? Please say yes or no.",
        "ask_disability": "Do you have a disability? Please say yes or no.",
        "ask_pregnant": "Are you pregnant at the moment? Please say yes or no.",
        "simple_female": "Are you a woman? Please say yes or no.",
        "ask_ref": "Okay. Please say your complaint or application number.",
        "complaint_which": "Do you want to file a new complaint, or check one you already filed? Say 'new', or say 'check'.",
        "complaint_text": "What is your complaint about? Tell me in a sentence or two.",
        "confirm_complaint": "I heard: {text}. Shall I register it? Please say yes or no.",
        "complaint_retry": "Okay, please tell me your complaint again.",
        "complaint_filed": "Done. Your complaint is registered. Your complaint number is: {ref}. Please keep it safe. Say this number anytime to check the status.",
        "ref_missing": "I did not hear a number. Please say your complaint or application number.",
        "track_found": "Complaint number {ref}, {title}. {status} {next}",
        "ref_not_found": "I could not find a complaint with number {digits}. Please say the number again.",
        "ref_not_found_final": "I still could not find number {digits}. Please check the number on your receipt or SMS, or ask at your nearest Common Service Centre.",
        "schemes_intro": "Good news. You can apply for these {n} schemes.",
        "schemes_intro_one": "Good news. You can apply for this one scheme.",
        "scheme_line": "{i}. {name}. {how}",
        "scheme_only": "{name}. {how}",
        "no_schemes": "I'm sorry, based on your answers none of these schemes fit you right now. Please don't worry. The staff at your nearest Common Service Centre can tell you about other help.",
        "offer_apply": "Shall I register your application for {name}? Please say yes or no.",
        "applied": "Done. Your application for {name} has been registered. Your number is: {ref}.",
        "anything_else": "Do you need any other help? Please say yes or no.",
        "goodbye": "Thank you. Take care. Press the big button if you want to talk again.",
        "noisy": "Sorry, it was noisy. Please say that again slowly.",
        "yesno_missing": "Please say only yes or no.",
        "simple_switch": "I will ask simple questions now. Just say yes or no.",
        "lang_q": "Tamil, Hindi or English?",
        "lang_locked": "Okay, we will talk in English.",
    },
}

STEPS = {
    "ask_intent", "simple_pension_q", "simple_elig_q", "pension_id", "confirm_id",
    "offer_fix", "ask_age", "confirm_age", "simple_age60", "ask_widow", "ask_land",
    "offer_apply", "offer_address", "anything_else", "ask_lang", "end",
    "ask_name", "confirm_name", "rep_age", "rep_confirm_age", "ask_gender",
    "elig_gender", "simple_female", "ask_pregnant", "ask_income", "ask_disability",
    "ref_id", "confirm_ref", "complaint_which", "complaint_text", "confirm_complaint",
}
# Features the home screen can open directly (event "start_intent"), skipping voice classification.
HUB_INTENTS = ("pension", "eligibility", "file_complaint", "track_status")
FREE_TEXT_STEPS = ("complaint_text",)  # anything said here is the complaint itself
COMPLAINT_MAX = 300  # characters kept from a spoken complaint
# Digit collection is shared: pension ID (pension_id -> confirm_id) and complaint number (ref_id -> confirm_ref).
CONFIRM_STEP = {"pension_id": "confirm_id", "ref_id": "confirm_ref"}
COLLECT_STEP = {v: k for k, v in CONFIRM_STEP.items()}
REF_TRIES = 2  # complaint-number lookups before giving up

# Eligibility questions after age + gender, in the order they are asked: (slot, step).
# widow / pregnant are only asked of women (see Turn.next_elig_step).
ELIG_YESNO = (("widow", "ask_widow"), ("pregnant", "ask_pregnant"), ("low_income", "ask_income"),
              ("disability", "ask_disability"), ("owns_land", "ask_land"))
ELIG_SLOTS = ("age", "gender", "widow", "pregnant", "low_income", "disability", "owns_land")
PREGNANCY_MAX_AGE = 50  # don't ask older women whether they are pregnant

DEFAULT_STATE = {
    "step": "ask_intent",
    "lang": None,          # locked language: "hi" | "ta" | "en" | None
    "probe": "hi",         # recogniser language to try while not locked
    "intent": None,
    "fails": 0,            # consecutive failures
    "simple": False,       # yes/no-only mode after 2 failures
    "digit_mode": False,
    "mismatch": 0,         # consecutive utterances in the *other* language
    "lang_asked": False,
    "return_step": None,
    "slots": {"candidate": None, "buffer": "", "pension_id": None, "age": None, "gender": None,
              "widow": None, "pregnant": None, "low_income": None, "disability": None,
              "owns_land": None, "offer": None, "ref_tries": 0,
              "complaint": None, "complaint_tries": 0},
    # Session report: the person's details, what happened, and where to return to.
    "profile": {"name": None, "age": None, "gender": None},
    "session": {},
    "report_return": None,
    "rpt_cand": None,      # name/age heard, waiting for confirmation
    "transcript": [],      # every turn of the visit: {"who": "user"|"agent", "text", "lang", "en"}
}

TRANSCRIPT_MAX = 400


def new_state(prefer: str | None = None, lang: str | None = None) -> dict:
    st = copy.deepcopy(DEFAULT_STATE)
    if prefer in ("hi", "ta"):
        st["probe"] = prefer
    st["lang"] = lang
    return st


def sanitize(raw) -> dict:
    """Merge a client-held state onto defaults so a malformed one can't crash us."""
    st = new_state()
    if not isinstance(raw, dict):
        return st
    for k, v in raw.items():
        if k in ("slots", "profile"):
            if isinstance(v, dict):
                st[k].update({sk: sv for sk, sv in v.items() if sk in st[k]})
        elif k == "session":
            if isinstance(v, dict):
                st[k] = v
        elif k == "transcript":
            if isinstance(v, list):
                st[k] = [t for t in v if isinstance(t, dict) and t.get("who") in ("user", "agent")
                         and isinstance(t.get("text"), str)][-TRANSCRIPT_MAX:]
        elif k in st:
            st[k] = v
    if st["report_return"] not in STEPS:
        st["report_return"] = None
    if st["lang"] not in LANGS:
        st["lang"] = None
    if st["probe"] not in ("hi", "ta"):
        st["probe"] = "hi"
    if st["step"] not in STEPS:
        st["step"] = "ask_intent"
    st["slots"]["buffer"] = "".join(c for c in str(st["slots"]["buffer"] or "") if c.isdigit())
    return st


def spaced(digits: str) -> str:
    return " ".join(digits)


def file_request(kind: str, details: dict, lang: str | None) -> str:
    taken = {g["ref"] for g in GRIEVANCES}
    ref = str(random.randint(100000, 999999))
    while ref in taken:
        ref = str(random.randint(100000, 999999))
    default = DATA["filed_complaint_status"]  # every new record starts as "received"
    GRIEVANCES.append({"ref": ref, "kind": kind, "lang": lang, "details": details,
                       "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "status": default["stage"],
                       "status_text": copy.deepcopy(default["status_text"]),
                       "next_step": copy.deepcopy(default["next_step"])})
    return ref


MONTHS = {
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त",
           "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்",
           "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
}


CALLBACK_DAYS = 3   # field officer calls within this many days
REMIND_DAYS = 2     # reminder this many days before the deadline
REPORT_STEPS = ("ask_name", "confirm_name", "rep_age", "rep_confirm_age", "ask_gender")


def spoken_date(iso: str) -> dict:
    """'2026-12-15' -> {'hi': '15 दिसंबर', 'ta': 'டிசம்பர் 15', 'en': 'December 15'}"""
    _, m, d = (int(x) for x in iso.split("-"))
    return {"hi": f"{d} {MONTHS['hi'][m - 1]}", "ta": f"{MONTHS['ta'][m - 1]} {d}",
            "en": f"{MONTHS['en'][m - 1]} {d}"}


def long_date(iso: str) -> dict:
    """'2026-12-15' -> {'hi': '15 दिसंबर 2026', 'ta': 'டிசம்பர் 15, 2026', 'en': 'December 15, 2026'}"""
    y = iso.split("-")[0]
    d = spoken_date(iso)
    return {"hi": f"{d['hi']} {y}", "ta": f"{d['ta']}, {y}", "en": f"{d['en']}, {y}"}


def nearest_centre() -> dict | None:
    return min(DATA.get("help_centres", []), key=lambda c: c["distance_km"], default=None)


def km(v) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


def find_complaint(ref: str) -> dict | None:
    """The live GRIEVANCES store first (anything filed this server run), then the seeded samples."""
    g = next((g for g in GRIEVANCES if g["ref"] == ref), None)
    if g:
        title = DATA["filed_complaint_title"]
        sc = scheme(g["details"].get("scheme", ""))
        rec = find_record(g["details"].get("pension_id") or "")
        if g["kind"] == "citizen_complaint" and g["details"].get("text"):
            title = {lg: g["details"]["text"] for lg in LANGS}  # their own words, as spoken
        elif sc:
            title = sc["name"]
        elif rec and rec.get("fix") and rec["fix"]["type"] == g["kind"]:
            title = rec["fix"]["label"]
        return {"ref": ref, "title": title, "stage": g["status"],
                "status_text": g["status_text"], "next_step": g["next_step"]}
    for c in DATA.get("sample_complaints", []):
        if c["ref"] == ref:
            return {"ref": ref, "title": c["title"], **c["status"]}
    return None


def find_record(digits: str) -> dict | None:
    for rec in DATA["pension_records"]:
        if digits in (rec["pension_id"], rec["mobile"]):
            return rec
    return None


_OPS = {
    ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b, "<": lambda a, b: a < b, "==": lambda a, b: a == b,
}


def _check(cond: dict, answers: dict) -> bool:
    value = answers.get(cond["field"])
    return value is not None and _OPS[cond["op"]](value, cond["value"])


def eligible(sc: dict, answers: dict) -> bool:
    """A scheme matches when ALL its `all` conditions and at least one `any` condition hold."""
    rules = sc["eligibility"]
    if not all(_check(c, answers) for c in rules.get("all", [])):
        return False
    return not rules.get("any") or any(_check(c, answers) for c in rules["any"])


def scheme(sid: str) -> dict | None:
    return next((s for s in DATA["schemes"] if s["id"] == sid), None)


# --------------------------------------------------------------------------- #
# Result cards: what was just spoken, as structured data for the screen. Display only: nothing in
# the conversation reads them. Text is in the active language; `status` is the language-free key
# the browser uses to pick the badge colour.
# --------------------------------------------------------------------------- #

CARD_TEXT = {
    "hi": {
        "title": {"pension": "पेंशन की स्थिति", "schemes": "आपके लिए योजनाएँ",
                  "complaint_filed": "शिकायत दर्ज हुई", "complaint_status": "शिकायत की स्थिति"},
        "status": {"stopped": "रुकी हुई है", "active": "चालू है", "received": "मिल गई है",
                   "under_review": "जाँच चल रही है", "approved": "मंज़ूर हो गई"},
        "labels": {"reason": "वजह", "monthly": "हर महीने", "pending": "रुकी हुई रकम",
                   "deadline": "आख़िरी तारीख़", "ticket": "आपका नंबर", "ref": "शिकायत नंबर",
                   "text": "आपकी शिकायत", "next_step": "आगे क्या होगा"},
    },
    "ta": {
        "title": {"pension": "ஓய்வூதிய நிலை", "schemes": "உங்களுக்கான திட்டங்கள்",
                  "complaint_filed": "புகார் பதிவானது", "complaint_status": "புகார் நிலை"},
        "status": {"stopped": "நிறுத்தப்பட்டுள்ளது", "active": "செயலில் உள்ளது", "received": "பெறப்பட்டது",
                   "under_review": "பரிசீலனையில் உள்ளது", "approved": "ஏற்கப்பட்டது"},
        "labels": {"reason": "காரணம்", "monthly": "மாதத் தொகை", "pending": "நிலுவைத் தொகை",
                   "deadline": "கடைசி தேதி", "ticket": "உங்கள் எண்", "ref": "புகார் எண்",
                   "text": "உங்கள் புகார்", "next_step": "அடுத்து என்ன"},
    },
    "en": {
        "title": {"pension": "Pension status", "schemes": "Schemes for you",
                  "complaint_filed": "Complaint registered", "complaint_status": "Complaint status"},
        "status": {"stopped": "Stopped", "active": "Active", "received": "Received",
                   "under_review": "Under review", "approved": "Approved"},
        "labels": {"reason": "Reason", "monthly": "Every month", "pending": "Amount held up",
                   "deadline": "Last date", "ticket": "Your number", "ref": "Complaint number",
                   "text": "Your complaint", "next_step": "What happens next"},
    },
}


def _card(kind: str, lang: str | None, status: str | None = None, **data) -> dict:
    txt = CARD_TEXT[lang or "en"]
    card = {"type": kind, "title": txt["title"][kind], "labels": txt["labels"], **data}
    if status:
        card["status"], card["status_label"] = status, txt["status"].get(status, status)
    return card


def pension_card(rec: dict, lang: str | None, ticket: str | None = None) -> dict:
    lg = lang or "en"
    return _card("pension", lang, rec.get("status"), reason=(rec.get("reason_text") or {}).get(lg),
                 monthly=rec.get("monthly_amount"), pending=rec.get("amount_pending"),
                 deadline=long_date(rec["deadline_date"])[lg] if rec.get("deadline_date") else None,
                 ticket=ticket)


def schemes_card(matches: list[dict], lang: str | None) -> dict:
    """Name + the first sentence of how to apply (the rest, e.g. the amount, is spoken)."""
    lg = lang or "en"
    return _card("schemes", lang, items=[{"name": sc["name"][lg], "how": re.split(r"(?<=[.।])\s+", sc["how"][lg])[0]}
                                         for sc in matches])


def complaint_filed_card(ref: str, text: str, lang: str | None) -> dict:
    return _card("complaint_filed", lang, "received", ref=ref, text=text)


def complaint_status_card(c: dict, lang: str | None) -> dict:
    return _card("complaint_status", lang, c.get("stage"), ref=c["ref"], next_step=c["next_step"][lang or "en"])


# --------------------------------------------------------------------------- #

class Turn:
    def __init__(self, st: dict):
        self.st = st
        self.segments: list[dict] = []
        self.listen = True
        self.ticket = None
        self.report = None
        self.card = None  # result card for the screen, see CARD_TEXT

    def say(self, key: str, both: bool = False, **kw):
        langs = ["hi", "ta"] if both or not self.st["lang"] else [self.st["lang"]]
        for lang in langs:
            args = {k: (v[lang] if isinstance(v, dict) else v) for k, v in kw.items()}
            text = TEXT[lang][key].format(**args)
            self.segments.append({"lang": lang, "text": text})
            en = None
            if lang != "en":
                try:
                    en = TEXT["en"][key].format(**{k: (v["en"] if isinstance(v, dict) else v) for k, v in kw.items()})
                except (KeyError, IndexError):
                    en = None
            self.st["transcript"].append({"who": "agent", "lang": lang, "text": text, "en": en})

    # ---- prompts ----------------------------------------------------------
    def ask(self):
        """Speak the question for the current step."""
        st, s = self.st, self.st["slots"]
        step = st["step"]
        if step in CONFIRM_STEP:  # pension_id, ref_id
            if not st["digit_mode"]:
                self.say("ask_id" if step == "pension_id" else "ask_ref")
            elif s["buffer"]:
                self.say("digit_progress", digits=spaced(s["buffer"]))
            else:
                self.say("digit_first")
        elif step in COLLECT_STEP:  # confirm_id, confirm_ref
            self.say("confirm_id", digits=spaced(s["candidate"] or ""))
        elif step == "offer_fix":
            rec = find_record(s["pension_id"] or "")
            self.say("offer_fix_q", fix=rec["fix"]["label"] if rec and rec.get("fix") else "")
        elif step == "confirm_age":
            self.say("confirm_age", age=s["candidate"])
        elif step == "offer_apply":
            sc = scheme(s["offer"] or "")
            self.say("offer_apply", name=sc["name"] if sc else "")
        elif step == "confirm_name":
            self.say("confirm_name", name=st["rpt_cand"] or "")
        elif step == "rep_age":
            self.say("ask_age")
        elif step == "rep_confirm_age":
            self.say("confirm_age", age=st["rpt_cand"] or "")
        elif step == "offer_address":
            c = nearest_centre()
            self.say("nearest_q", name=c["name"] if c else "")
        elif step == "elig_gender":
            self.say("ask_gender")
        elif step == "confirm_complaint":
            self.say("confirm_complaint", text=s["complaint"] or "")
        elif step == "ask_lang":
            self.say("lang_q", both=True)
        elif step == "end":
            self.say("goodbye")
            self.listen = False
        else:  # ask_intent, simple_*, ask_age, ask_land, anything_else
            self.say(step)

    def fail(self, key: str = "noisy", ask: bool = True):
        """Count a failed turn; after 2 in a row, switch to yes/no questions."""
        st = self.st
        st["fails"] += 1
        if not st["lang"]:  # still unsure of the language: try the other recogniser
            st["probe"] = "ta" if st["probe"] == "hi" else "hi"
        self.say(key)
        if st["fails"] >= 2 and not st["simple"] and st["step"] not in FREE_TEXT_STEPS:
            st["simple"] = True
            st["step"] = {"ask_intent": "simple_pension_q", "ask_age": "simple_age60",
                          "elig_gender": "simple_female"}.get(st["step"], st["step"])
            if st["step"] in CONFIRM_STEP:
                st["digit_mode"] = True
            self.say("simple_switch")
            ask = True
        if ask:
            self.ask()

    def ok(self):
        self.st["fails"] = 0

    # ---- step transitions -------------------------------------------------
    def start_intent(self, which: str, ref: str = ""):
        st = self.st
        self.ok()
        st["intent"] = which
        st["slots"] = copy.deepcopy(DEFAULT_STATE["slots"])
        st["digit_mode"] = st["simple"]
        if which == "pension":
            st["step"] = "pension_id"
        elif which == "track_status":
            st["step"] = "ref_id"
            if ref:  # "check complaint 452189": number already given, go straight to confirming it
                return self.to_confirm_id(ref)
        elif which == "file_complaint":
            st["step"] = "complaint_text"
        elif which == "complaint":  # complaint word, but file or check?
            st["step"] = "complaint_which"
        else:
            st["step"] = "simple_age60" if st["simple"] else "ask_age"
        self.ask()

    def to_confirm_id(self, digits: str):
        self.ok()
        self.st["slots"]["candidate"] = digits
        step = self.st["step"]  # from a collect step, or already at its confirm step (number repeated)
        self.st["step"] = step if step in COLLECT_STEP else CONFIRM_STEP.get(step, "confirm_id")
        self.ask()

    def report_status(self):
        """Look up the confirmed complaint number and speak its status (or let them retry once)."""
        st, s = self.st, self.st["slots"]
        ref = s["candidate"] or ""
        c = find_complaint(ref)
        checks = [x for x in st["session"].get("status_checks", []) if x.get("ref") != ref]
        if c:
            self.ok()
            checks.append({"ref": ref, "found": True, "title": c["title"],
                           "status": c["status_text"], "next": c["next_step"], "stage": c.get("stage")})
            st["session"]["status_checks"] = checks[-5:]
            self.card = complaint_status_card(c, st["lang"])
            return self.to_anything_else("track_found", ref=spaced(ref), title=c["title"],
                                         status=c["status_text"], next=c["next_step"])
        s["ref_tries"] += 1
        s["candidate"], s["buffer"] = None, ""
        if s["ref_tries"] < REF_TRIES:  # say so and let them try again
            st["step"] = "ref_id"
            return self.say("ref_not_found", digits=spaced(ref))
        checks.append({"ref": ref, "found": False})
        st["session"]["status_checks"] = checks[-5:]
        return self.to_anything_else("ref_not_found_final", digits=spaced(ref))

    def to_anything_else(self, lead: str | None = None, **kw):
        if lead:
            self.say(lead, **kw)
        self.st["step"] = "anything_else"
        self.ask()

    def offer_centre(self, lead: str, follow_up: str | None = None, **kw):
        """Feature 2: after the file/don't-file answer, point to the nearest help centre.
        Feature 3: a filed request first gets the field-officer call + reminder line."""
        self.say(lead, **kw)
        if follow_up is not None:
            if follow_up:
                self.say("follow_up", remind=spoken_date(follow_up))
            else:
                self.say("follow_up_nodate")
        c = nearest_centre()
        if not c:
            return self.to_anything_else()
        self.st["step"] = "offer_address"
        self.st["session"]["centre"] = c["id"]
        self.say("nearest", name=c["name"], street=c["street"], km=km(c["distance_km"]), hours=c["hours"])

    def begin_report(self):
        """Ask for whatever details are missing, then hand the report to the browser."""
        st = self.st
        if st["step"] not in REPORT_STEPS and st["step"] not in ("ask_intent", "anything_else", "end"):
            st["report_return"] = st["step"]  # resume the interrupted question afterwards
        self.next_report_step()

    def next_report_step(self):
        st, p = self.st, self.st["profile"]
        st["rpt_cand"] = None
        if not p["name"]:
            st["step"] = "ask_name"
        elif not p["age"]:
            st["step"] = "rep_age"
        elif not p["gender"]:
            st["step"] = "ask_gender"
        else:
            self.report = build_report(st)
            self.say("report_ready", name=p["name"])
            back, st["report_return"] = st["report_return"], None
            if back in ("elig_gender", "simple_female"):  # the report just asked their gender
                return self.next_elig_step()
            if back:
                st["step"] = back
                return self.ask()
            return self.to_anything_else()
        self.ask()

    def next_elig_step(self):
        """After age: ask the first eligibility question still unanswered, else list the schemes."""
        st, s = self.st, self.st["slots"]
        if s["gender"] is None and st["profile"]["gender"]:  # already told us (e.g. for the report)
            s["gender"] = st["profile"]["gender"]
        if s["gender"] is None:
            st["step"] = "simple_female" if st["simple"] else "elig_gender"
            return self.ask()
        if s["gender"] != "female":  # widow / pregnant are only asked of women
            s["widow"] = False if s["widow"] is None else s["widow"]
            s["pregnant"] = False if s["pregnant"] is None else s["pregnant"]
        elif s["pregnant"] is None and (s["age"] or 0) >= PREGNANCY_MAX_AGE:
            s["pregnant"] = False
        for slot, step in ELIG_YESNO:
            if s[slot] is None:
                st["step"] = step
                return self.ask()
        return self.show_schemes()

    def show_schemes(self):
        st, s = self.st, self.st["slots"]
        matches = [sc for sc in DATA["schemes"] if eligible(sc, s)]
        # record this eligibility check (a new check replaces an older one)
        st["session"]["eligibility"] = {k: s[k] for k in ELIG_SLOTS}
        st["session"]["schemes"] = [sc["id"] for sc in matches]
        st["session"].pop("applied", None)
        st["session"].pop("apply_declined", None)
        if not matches:
            return self.to_anything_else("no_schemes")
        self.card = schemes_card(matches, st["lang"])
        if len(matches) == 1:
            self.say("schemes_intro_one")
        else:
            self.say("schemes_intro", n=len(matches))
        for i, sc in enumerate(matches, 1):
            self.say("scheme_line" if len(matches) > 1 else "scheme_only", i=i, name=sc["name"], how=sc["how"])
        s["offer"] = matches[0]["id"]
        st["step"] = "offer_apply"
        self.ask()


def _first(texts, fn):
    for t in texts:
        v = fn(t)
        if v not in (None, "", False):
            return v
    return None


def _utterance(turn: Turn, texts: list[str], confidence: float | None):
    st, s = turn.st, turn.st["slots"]
    text = texts[0] if texts else ""
    if not text.strip() or (confidence is not None and 0 < confidence < LOW_CONFIDENCE):
        return turn.fail()

    if st["step"] == "end":
        st["step"] = "ask_intent"

    # --- language: answer to "Tamil or Hindi?" ---------------------------------
    if st["step"] == "ask_lang":
        choice = _first(texts, nlu.language_choice) or nlu.detect_language(text)[0] or st["lang"]
        st["lang"], st["mismatch"] = choice, 0
        st["step"] = st["return_step"] or "ask_intent"
        turn.ok()
        turn.say("lang_locked")
        return turn.ask()

    # --- language: detect, lock, or notice switching ---------------------------
    lang, strong = nlu.detect_language(text)
    if not st["lang"]:
        if lang and (strong or nlu.classify_intent(text)):
            st["lang"] = lang
        else:
            return turn.fail("noisy" if st["step"] != "ask_intent" else "unclear",
                             ask=st["step"] != "ask_intent")
    elif lang and strong and lang != st["lang"] and not st["lang_asked"]:
        st["mismatch"] += 1
        if st["mismatch"] >= 2:
            st["return_step"], st["step"], st["lang_asked"] = st["step"], "ask_lang", True
            return turn.ask()
    elif lang == st["lang"]:
        st["mismatch"] = 0

    step = st["step"]
    yn = next((v for v in map(nlu.yes_no, texts) if v is not None), None)

    # --- "report" works from any question except while collecting report details
    if step not in REPORT_STEPS + FREE_TEXT_STEPS and any(nlu.is_report(t) for t in texts):
        turn.ok()
        return turn.begin_report()

    if step == "ask_name":
        name = _first(texts, nlu.parse_name)
        if not name:
            return turn.fail("name_missing", ask=False)
        turn.ok()
        st["rpt_cand"], st["step"] = name, "confirm_name"
        return turn.ask()

    if step == "confirm_name":
        if yn is True:
            turn.ok()
            st["profile"]["name"] = st["rpt_cand"]
            return turn.next_report_step()
        if yn is False:  # let them say it again
            turn.ok()
            st["rpt_cand"], st["step"] = None, "ask_name"
            return turn.say("name_retry")
        name = _first(texts, nlu.parse_name)
        if name:  # they just said the name again
            turn.ok()
            st["rpt_cand"] = name
            return turn.ask()
        return turn.fail("yesno_missing")

    if step == "rep_age":
        age = _first(texts, nlu.parse_age)
        if not age:
            return turn.fail("age_missing", ask=False)
        turn.ok()
        st["rpt_cand"], st["step"] = age, "rep_confirm_age"
        return turn.ask()

    if step == "rep_confirm_age":
        if yn is True:
            turn.ok()
            st["profile"]["age"] = st["rpt_cand"]
            return turn.next_report_step()
        if yn is False:
            turn.ok()
            st["rpt_cand"], st["step"] = None, "rep_age"
            return turn.say("age_retry")
        age = _first(texts, nlu.parse_age)
        if age:
            st["rpt_cand"] = age
            return turn.ask()
        return turn.fail("yesno_missing")

    if step == "ask_gender":
        gender = _first(texts, nlu.parse_gender)
        if not gender:
            return turn.fail("gender_missing", ask=False)
        turn.ok()
        st["profile"]["gender"] = gender
        return turn.next_report_step()

    if step == "complaint_which":
        which = _first(texts, nlu.complaint_choice)
        if not which:
            return turn.fail("noisy")
        return turn.start_intent(which, ref=_first(texts, nlu.ref_digits) or "")

    if step == "complaint_text":
        desc = " ".join(text.split())[:COMPLAINT_MAX]
        if len(desc) < 2:
            return turn.fail("noisy")
        turn.ok()
        s["complaint"], st["step"] = desc, "confirm_complaint"
        return turn.ask()

    if step == "confirm_complaint":
        if yn is None:
            return turn.fail("yesno_missing")
        turn.ok()
        if yn is False:  # re-ask for the complaint
            s["complaint"], st["step"] = None, "complaint_text"
            return turn.say("complaint_retry")
        ref = file_request("citizen_complaint", {"text": s["complaint"]}, st["lang"])
        turn.ticket = {"ref": ref, "kind": "citizen_complaint", "title": s["complaint"]}
        st["session"].setdefault("complaints_filed", []).append({"ref": ref, "text": s["complaint"]})
        st["session"]["complaints_filed"] = st["session"]["complaints_filed"][-5:]
        turn.card = complaint_filed_card(ref, s["complaint"], st["lang"])
        return turn.to_anything_else("complaint_filed", ref=spaced(ref))

    if step in ("ask_intent", "anything_else", "simple_pension_q", "simple_elig_q"):
        which = _first(texts, nlu.classify_intent)
        if not which and step == "ask_intent":
            which = nlu.llm_intent(text)
        ref = _first(texts, nlu.ref_digits) or ""
        if not which and ref and find_complaint(ref):  # "Say this number anytime to check the status"
            which = "track_status"
        if which:
            return turn.start_intent(which, ref=ref if which == "track_status" else "")
        if step == "anything_else":
            if yn is True:
                st["step"] = "ask_intent"
                turn.ok()
                return turn.ask()
            if yn is False:
                st["step"] = "end"
                return turn.ask()
            return turn.fail("yesno_missing", ask=False) if st["simple"] else turn.fail("unclear", ask=False)
        if step == "simple_pension_q":
            if yn is True:
                return turn.start_intent("pension")
            if yn is False:
                st["step"] = "simple_elig_q"
                turn.ok()
                return turn.ask()
            return turn.fail("yesno_missing")
        if step == "simple_elig_q":
            if yn is True:
                return turn.start_intent("eligibility")
            if yn is False:  # back one step
                st["step"] = "simple_pension_q"
                turn.ok()
                return turn.ask()
            return turn.fail("yesno_missing")
        return turn.fail("unclear", ask=False)

    if step in CONFIRM_STEP:  # pension_id or ref_id: same digit collection
        missing = "id_missing" if step == "pension_id" else "ref_missing"
        digits = _first(texts, nlu.digit_string) or ""
        if st["digit_mode"]:
            if len(digits) >= 4 and not s["buffer"]:
                return turn.to_confirm_id(digits)
            if digits:
                s["buffer"] += digits
                turn.ok()
                if len(s["buffer"]) >= 10:
                    return turn.to_confirm_id(s["buffer"])
                return turn.ask()
            if nlu.is_done(text):
                if len(s["buffer"]) >= 4:
                    return turn.to_confirm_id(s["buffer"])
                turn.say("digit_short")
                return turn.ask()
            return turn.fail(missing, ask=False)
        if len(digits) >= 4:
            return turn.to_confirm_id(digits)
        if digits:  # a few digits: they're going digit by digit
            st["digit_mode"], s["buffer"] = True, digits
            turn.ok()
            return turn.ask()
        return turn.fail(missing, ask=False)

    if step in COLLECT_STEP:  # confirm_id or confirm_ref
        if yn is True and step == "confirm_ref":
            return turn.report_status()
        if yn is True:
            rec = find_record(s["candidate"] or "")
            if not rec:
                turn.say("not_found", digits=spaced(s["candidate"] or ""))
                s["candidate"], s["buffer"], st["step"] = None, "", "pension_id"
                return
            turn.ok()
            s["pension_id"] = s["candidate"]
            st["session"]["pension_id"] = s["pension_id"]
            turn.card = pension_card(rec, st["lang"])
            if rec.get("fix"):
                st["step"] = "offer_fix"
                if rec.get("monthly_amount") and rec.get("deadline_date"):
                    # Feature 1: say what is at stake before offering the fix.
                    turn.say("status_reason", status=rec["status_text"], reason=rec["reason_text"])
                    turn.say("stakes", monthly=rec["monthly_amount"],
                             pending=rec.get("amount_pending", 0),
                             deadline=spoken_date(rec["deadline_date"]), fix=rec["fix"]["label"])
                    return turn.say("offer_fix_q", fix=rec["fix"]["label"])
                return turn.say("offer_fix", status=rec["status_text"], reason=rec["reason_text"],
                                fix=rec["fix"]["label"])
            return turn.to_anything_else("status_ok", status=rec["status_text"])
        if yn is False:  # back one step, offer digit-by-digit
            s["candidate"], s["buffer"] = None, ""
            st["step"], st["digit_mode"] = COLLECT_STEP[step], True
            turn.ok()
            return turn.say("id_retry")
        digits = _first(texts, nlu.digit_string) or ""
        if len(digits) >= 4:  # they just repeated the number
            return turn.to_confirm_id(digits)
        return turn.fail("yesno_missing")

    if step == "offer_fix":
        if yn is None:
            return turn.fail("yesno_missing")
        turn.ok()
        if yn:
            rec = find_record(s["pension_id"] or "")
            ref = file_request(rec["fix"]["type"], {"pension_id": s["pension_id"]}, st["lang"])
            turn.ticket = {"ref": ref, "kind": rec["fix"]["type"], "title": rec["fix"]["label"][st["lang"]]}
            turn.card = pension_card(rec, st["lang"], ticket=ref)
            g = GRIEVANCES[-1]
            g["follow_up"] = {"officer_call_by": (date.today() + timedelta(days=CALLBACK_DAYS)).isoformat(),
                              "call_to": rec["mobile"], "reminder_on": None}
            remind = ""
            if rec.get("deadline_date"):
                remind = (date.fromisoformat(rec["deadline_date"]) - timedelta(days=REMIND_DAYS)).isoformat()
                g["follow_up"]["reminder_on"] = remind
            st["session"].update(pension_action="filed", pension_ref=ref,
                                 follow_up={"call_by": g["follow_up"]["officer_call_by"], "remind": remind})
            return turn.offer_centre("filed", follow_up=remind, ref=spaced(ref))
        st["session"]["pension_action"] = "not_filed"
        return turn.offer_centre("not_filed")

    if step == "offer_address":
        if yn is None:
            return turn.fail("yesno_missing")
        turn.ok()
        c = nearest_centre()
        if yn and c:
            rec = find_record(s["pension_id"] or "")
            mobile = rec["mobile"] if rec else ""
            SMS_OUTBOX.append({"to": mobile, "lang": st["lang"], "centre": c["id"],
                               "text": f'{c["name"][st["lang"] or "en"]}, {c["address"][st["lang"] or "en"]}',
                               "sent_at": time.strftime("%Y-%m-%d %H:%M:%S")})
            st["session"]["address_sent"] = True
            return turn.to_anything_else("address_sent", last4=spaced(mobile[-4:]))
        return turn.to_anything_else("address_not_sent")

    if step == "ask_age":
        age = _first(texts, nlu.parse_age)
        if not age:
            return turn.fail("age_missing", ask=False)
        turn.ok()
        s["candidate"], st["step"] = age, "confirm_age"
        return turn.ask()

    if step == "confirm_age":
        if yn is True:
            turn.ok()
            s["age"] = s["candidate"]
            st["profile"]["age"] = s["candidate"]  # reused by the report
            return turn.next_elig_step()
        if yn is False:  # back one step
            s["candidate"], st["step"] = None, "ask_age"
            turn.ok()
            return turn.say("age_retry")
        age = _first(texts, nlu.parse_age)
        if age:
            s["candidate"] = age
            return turn.ask()
        return turn.fail("yesno_missing")

    if step == "simple_age60":
        if yn is None:
            age = _first(texts, nlu.parse_age)  # they said a number anyway
            if not age:
                return turn.fail("yesno_missing")
            s["candidate"], st["step"] = age, "confirm_age"
            turn.ok()
            return turn.ask()
        turn.ok()
        # yes/no mode only needs to know the 60+ threshold; any adult age works otherwise
        s["age"] = 60 if yn else 45
        return turn.next_elig_step()

    if step == "elig_gender":
        gender = _first(texts, nlu.parse_gender)
        if not gender:
            return turn.fail("gender_missing", ask=False)
        turn.ok()
        s["gender"] = st["profile"]["gender"] = gender  # also reused by the report
        return turn.next_elig_step()

    if step == "simple_female":
        if yn is None:
            gender = _first(texts, nlu.parse_gender)  # they said "woman"/"man" anyway
            if not gender:
                return turn.fail("yesno_missing")
            s["gender"] = st["profile"]["gender"] = gender
        elif yn:
            s["gender"] = st["profile"]["gender"] = "female"
        else:  # "no": not a woman, but we don't know male vs other, so keep the profile blank
            s["gender"] = "not_female"
        turn.ok()
        return turn.next_elig_step()

    elig_slot = next((slot for slot, q in ELIG_YESNO if q == step), None)
    if elig_slot:  # ask_widow, ask_pregnant, ask_income, ask_disability, ask_land
        if yn is None:
            return turn.fail("yesno_missing")
        turn.ok()
        s[elig_slot] = yn
        return turn.next_elig_step()

    if step == "offer_apply":
        if yn is None:
            return turn.fail("yesno_missing")
        turn.ok()
        sc = scheme(s["offer"] or "")
        if yn and sc:
            ref = file_request("scheme_application", {"scheme": sc["id"], **{k: s[k] for k in ELIG_SLOTS}},
                               st["lang"])
            turn.ticket = {"ref": ref, "kind": sc["id"], "title": sc["name"][st["lang"]]}
            st["session"]["applied"] = {"scheme": sc["id"], "ref": ref}
            return turn.to_anything_else("applied", name=sc["name"], ref=spaced(ref))
        if sc:
            st["session"]["apply_declined"] = sc["id"]
        return turn.to_anything_else("not_filed")

    st["step"] = "ask_intent"
    turn.ask()


def next_task(state, lang: str | None = None) -> dict:
    """Clean conversation for the same person and visit: keeps the language, profile, session and transcript."""
    prev = sanitize(state)
    chosen = lang if lang in LANGS else None
    st = new_state(prev["probe"], chosen or prev["lang"])
    st["lang_asked"] = bool(chosen) or prev["lang_asked"]  # picked on the language screen: stays locked
    st["profile"], st["session"], st["transcript"] = prev["profile"], prev["session"], prev["transcript"]
    return st


def converse(event: str, state=None, text: str | None = None, alternatives=None,
             confidence: float | None = None, lang: str | None = None,
             prefer: str | None = None, intent: str | None = None) -> dict:
    if event == "start":
        if lang in LANGS:  # chosen on the language picker: locked for the session
            st = new_state(lang=lang)
            st["lang_asked"] = True
            turn = Turn(st)
            turn.say("greeting")
        else:
            st = new_state(prefer)
            turn = Turn(st)
            turn.say("greeting", both=True)
    elif event == "restart":
        st = next_task(state)
        turn = Turn(st)
        turn.ask()
    elif event == "start_intent" and intent in HUB_INTENTS:  # a home-screen card was tapped
        st = next_task(state, lang)
        turn = Turn(st)
        turn.start_intent(intent)
    elif event in ("hub", "start_intent"):  # home screen: short prompt, then classify what they say
        st = next_task(state, lang)
        turn = Turn(st)
        turn.say("hub_prompt")
    else:
        st = sanitize(state)
        turn = Turn(st)
        if event == "set_lang" and lang in LANGS:
            st["lang"], st["lang_asked"], st["mismatch"] = lang, True, 0
            if st["step"] == "ask_lang":
                st["step"] = st["return_step"] or "ask_intent"
            turn.say("lang_locked")
            turn.ask()
        elif event == "report":  # the "Download report" button
            if not st["lang"] and lang in LANGS:
                st["lang"], st["lang_asked"] = lang, True
            L = st["lang"] or "en"
            st["transcript"].append({"who": "user", "lang": L, "text": REPORT_TEXT[L]["pressed"],
                                     "en": REPORT_TEXT["en"]["pressed"] if L != "en" else None})
            turn.begin_report()
        elif event == "utterance":
            texts = [t for t in [text or "", *(alternatives or [])] if isinstance(t, str)]
            if (text or "").strip():  # what the recogniser heard (or what was typed)
                st["transcript"].append({"who": "user", "lang": st["lang"], "text": text.strip(), "en": None})
            _utterance(turn, texts, confidence)
        elif st["step"] == "complaint_text":  # silence while describing: re-ask once, then move on
            s = st["slots"]
            s["complaint_tries"] += 1
            if s["complaint_tries"] <= 1:
                turn.say("noisy")
                turn.ask()
            else:
                turn.to_anything_else("not_filed")
        else:  # "noinput" (silence ~5s) or anything unknown
            turn.fail()

    if turn.report:  # rebuild last so the transcript includes this turn's own lines
        turn.report = build_report(st)
    st["transcript"] = st["transcript"][-TRANSCRIPT_MAX:]
    return {
        "state": st,
        "segments": turn.segments,
        "listen": turn.listen,
        "listen_lang": LISTEN_LANG[st["lang"] or st["probe"]],
        "ticket": turn.ticket,
        "report": turn.report,
        "card": turn.card,
    }


# --------------------------------------------------------------------------- #
# Session report (printed to PDF by the browser, in the chosen language + English)
# --------------------------------------------------------------------------- #

REPORT_TEXT = {
    "hi": {
        "title": "कुरलवाणी — सत्र रिपोर्ट",
        "name": "नाम", "age": "उम्र", "gender": "लिंग", "date": "तारीख़", "language": "भाषा",
        "benefit": "चर्चा की गई योजना", "status": "स्थिति और कारण",
        "stakes": "दांव पर राशि और आख़िरी तारीख़", "action": "की गई कार्रवाई और पुष्टि नंबर",
        "office": "नज़दीकी कार्यालय और समय", "follow": "आगे क्या होगा",
        "none": "इस सत्र में चर्चा नहीं हुई",
        "benefit_pension": "पेंशन — {fix} नवीनीकरण",
        "benefit_schemes": "जिन योजनाओं के लिए आप पात्र हैं: {names}",
        "stakes_val": "हर महीने ₹{monthly} रुके हुए हैं; अब तक लगभग ₹{pending} बाकी। आख़िरी तारीख़: {deadline}।",
        "action_filed": "{fix} की अर्ज़ी दर्ज की गई। पुष्टि नंबर: {ref}",
        "action_not_filed": "कोई अर्ज़ी दर्ज नहीं की गई।",
        "action_applied": "{name} के लिए आवेदन दर्ज किया गया। नंबर: {ref}",
        "office_val": "{name}, {address} — {km} किमी, {hours} तक खुला।",
        "address_sent": "पता फ़ोन पर भेजा गया।",
        "follow_val": "फ़ील्ड अधिकारी {call_by} तक आपके रजिस्टर्ड नंबर पर फ़ोन करेंगे।",
        "remind_val": "याद दिलाने की तारीख़: {remind}।",
        "follow_none": "कोई अर्ज़ी दर्ज नहीं हुई, इसलिए कोई कॉल तय नहीं है। ऊपर दिए केंद्र पर जाइए।",
        "summary": "सारांश", "transcript": "पूरी बातचीत", "you": "आप", "agent": "कुरलवाणी",
        "no_turns": "कोई बातचीत दर्ज नहीं हुई।",
        "pressed": "(रिपोर्ट डाउनलोड बटन दबाया)",
        "schemes": "जिन योजनाओं के आप पात्र हैं", "apply": "योजना आवेदन",
        "benefit_elig": "कल्याण योजनाओं की पात्रता जाँच",
        "scheme_line": "• {name}: {how}",
        "schemes_none": "आपके जवाबों से कोई योजना मेल नहीं खाई।",
        "apply_declined": "आपने अभी {name} के लिए आवेदन नहीं किया।",
        "apply_none": "कोई आवेदन दर्ज नहीं हुआ।",
        "track": "शिकायत / आवेदन की स्थिति", "benefit_track": "शिकायत या आवेदन की स्थिति की जाँच",
        "track_line": "• {ref} — {title}: {status} {next}",
        "track_missing": "• {ref}: यह नंबर नहीं मिला।",
        "benefit_complaint": "नई शिकायत दर्ज की गई",
        "complaint_line": "शिकायत दर्ज की गई, नंबर {ref}: \"{text}\"",
        "footer": "यह एक मुफ़्त सरकारी सेवा है। किसी एजेंट को पैसे न दें।",
    },
    "ta": {
        "title": "குரல்வாணி — அமர்வு அறிக்கை",
        "name": "பெயர்", "age": "வயது", "gender": "பாலினம்", "date": "தேதி", "language": "மொழி",
        "benefit": "பேசப்பட்ட நலத்திட்டம்", "status": "நிலை மற்றும் காரணம்",
        "stakes": "நிலுவைத் தொகை மற்றும் கடைசி தேதி", "action": "எடுத்த நடவடிக்கை மற்றும் உறுதி எண்",
        "office": "அருகிலுள்ள அலுவலகம் மற்றும் நேரம்", "follow": "அடுத்து என்ன நடக்கும்",
        "none": "இந்த அமர்வில் பேசப்படவில்லை",
        "benefit_pension": "ஓய்வூதியம் — {fix} புதுப்பித்தல்",
        "benefit_schemes": "நீங்கள் தகுதியான திட்டங்கள்: {names}",
        "stakes_val": "ஒவ்வொரு மாதமும் ₹{monthly} நிறுத்தப்பட்டுள்ளது; இதுவரை சுமார் ₹{pending} நிலுவை. கடைசி தேதி: {deadline}.",
        "action_filed": "{fix} விண்ணப்பம் பதிவு செய்யப்பட்டது. உறுதி எண்: {ref}",
        "action_not_filed": "எந்த விண்ணப்பமும் பதிவு செய்யப்படவில்லை.",
        "action_applied": "{name} விண்ணப்பம் பதிவு செய்யப்பட்டது. எண்: {ref}",
        "office_val": "{name}, {address} — {km} கி.மீ., {hours} வரை திறந்திருக்கும்.",
        "address_sent": "முகவரி தொலைபேசிக்கு அனுப்பப்பட்டது.",
        "follow_val": "களப் பணியாளர் {call_by}க்குள் உங்கள் பதிவு செய்த எண்ணுக்கு அழைப்பார்.",
        "remind_val": "நினைவூட்டல் தேதி: {remind}.",
        "follow_none": "விண்ணப்பம் பதிவு செய்யப்படவில்லை, அதனால் அழைப்பு திட்டமிடப்படவில்லை. மேலே உள்ள மையத்துக்குச் செல்லுங்கள்.",
        "summary": "சுருக்கம்", "transcript": "முழு உரையாடல்", "you": "நீங்கள்", "agent": "குரல்வாணி",
        "no_turns": "உரையாடல் எதுவும் பதிவாகவில்லை.",
        "pressed": "(அறிக்கை பதிவிறக்கப் பொத்தானை அழுத்தினீர்கள்)",
        "schemes": "நீங்கள் தகுதியான திட்டங்கள்", "apply": "திட்ட விண்ணப்பம்",
        "benefit_elig": "நலத்திட்டத் தகுதிச் சோதனை",
        "scheme_line": "• {name}: {how}",
        "schemes_none": "உங்கள் பதில்களுக்கு எந்தத் திட்டமும் பொருந்தவில்லை.",
        "apply_declined": "{name}க்கு இப்போது விண்ணப்பிக்க வேண்டாம் என்று சொன்னீர்கள்.",
        "apply_none": "எந்த விண்ணப்பமும் பதிவு செய்யப்படவில்லை.",
        "track": "புகார் / விண்ணப்ப நிலை", "benefit_track": "புகார் அல்லது விண்ணப்ப நிலைச் சோதனை",
        "track_line": "• {ref} — {title}: {status} {next}",
        "track_missing": "• {ref}: இந்த எண் கிடைக்கவில்லை.",
        "benefit_complaint": "புதிய புகார் பதிவு",
        "complaint_line": "புகார் பதிவு செய்யப்பட்டது, எண் {ref}: \"{text}\"",
        "footer": "இது ஒரு இலவச அரசு சேவை. எந்த முகவருக்கும் பணம் கொடுக்காதீர்கள்.",
    },
    "en": {
        "title": "KuralVaani — Session Report",
        "name": "Name", "age": "Age", "gender": "Gender", "date": "Date", "language": "Language",
        "benefit": "Benefit discussed", "status": "Status and reason",
        "stakes": "Amount at stake and deadline", "action": "Action taken and confirmation number",
        "office": "Nearest office and hours", "follow": "Follow-up",
        "none": "Not discussed in this session",
        "benefit_pension": "Pension — {fix} renewal",
        "benefit_schemes": "Schemes you qualify for: {names}",
        "stakes_val": "₹{monthly} per month stopped; about ₹{pending} held up so far. Deadline: {deadline}.",
        "action_filed": "Request filed for your {fix}. Confirmation number: {ref}",
        "action_not_filed": "No request was filed.",
        "action_applied": "Application for {name} registered. Number: {ref}",
        "office_val": "{name}, {address} — {km} km, open until {hours}.",
        "address_sent": "Address sent to phone.",
        "follow_val": "A field officer will call your registered number by {call_by}.",
        "remind_val": "Reminder on {remind}.",
        "follow_none": "No request was filed, so no call is scheduled. Visit the centre above.",
        "summary": "Summary", "transcript": "Full transcript", "you": "You", "agent": "KuralVaani",
        "no_turns": "No conversation was recorded.",
        "pressed": "(pressed the Download report button)",
        "schemes": "Schemes you qualify for", "apply": "Scheme application",
        "benefit_elig": "Eligibility check for welfare schemes",
        "scheme_line": "• {name}: {how}",
        "schemes_none": "No scheme matched your answers.",
        "apply_declined": "You chose not to apply for {name} now.",
        "apply_none": "No application was registered.",
        "track": "Complaint / application status", "benefit_track": "Status check of a complaint or application",
        "track_line": "• {ref} — {title}: {status} {next}",
        "track_missing": "• {ref}: this number was not found.",
        "benefit_complaint": "New complaint registered",
        "complaint_line": "Complaint registered, number {ref}: \"{text}\"",
        "footer": "This is a free government service. Do not pay any agent.",
    },
}
GENDER_TEXT = {
    "male": {"hi": "पुरुष", "ta": "ஆண்", "en": "Male"},
    "female": {"hi": "महिला", "ta": "பெண்", "en": "Female"},
    "other": {"hi": "अन्य", "ta": "மற்றவை", "en": "Other"},
}
LANG_TEXT = {"hi": {"hi": "हिंदी", "ta": "இந்தி", "en": "Hindi"},
             "ta": {"hi": "तमिल", "ta": "தமிழ்", "en": "Tamil"},
             "en": {"hi": "अंग्रेज़ी", "ta": "ஆங்கிலம்", "en": "English"}}


def build_report(st: dict) -> dict:
    """Everything the browser needs to print the report: each line in the chosen language + English."""
    L = st["lang"] or "en"
    langs = [L, "en"]
    ss, p = st["session"], st["profile"]

    def rt(key, **kw):
        out = {}
        for lg in langs:
            args = {k: (v[lg] if isinstance(v, dict) else v) for k, v in kw.items()}
            out[lg] = REPORT_TEXT[lg][key].format(**args)
        return out

    def join(*parts):
        parts = [x for x in parts if x]
        return {lg: " ".join(x[lg] for x in parts) for lg in langs}

    def pick(d):
        return {lg: d[lg] for lg in langs}

    none = rt("none")
    rec = find_record(ss.get("pension_id") or "")
    benefit = status = stakes = action = follow = none

    if rec:
        fix = rec["fix"]["label"] if rec.get("fix") else {lg: "" for lg in LANGS}
        benefit = rt("benefit_pension", fix=fix)
        status = (pick(rec["status_text"]) if not rec.get("reason_text")
                  else {lg: TEXT[lg]["status_reason"].format(status=rec["status_text"][lg],
                                                             reason=rec["reason_text"][lg]) for lg in langs})
        if rec.get("monthly_amount") and rec.get("deadline_date"):
            stakes = rt("stakes_val", monthly=rec["monthly_amount"], pending=rec.get("amount_pending", 0),
                        deadline=long_date(rec["deadline_date"]))
        if ss.get("pension_action") == "filed":
            action = rt("action_filed", fix=fix, ref=ss.get("pension_ref", ""))
            fu = ss.get("follow_up") or {}
            follow = join(rt("follow_val", call_by=long_date(fu["call_by"])) if fu.get("call_by") else None,
                          rt("remind_val", remind=long_date(fu["remind"])) if fu.get("remind") else None)
        elif ss.get("pension_action") == "not_filed":
            action = rt("action_not_filed")
            follow = rt("follow_none")

    # eligibility / schemes
    schemes_v = apply_v = none
    if "eligibility" in ss or ss.get("schemes"):
        eb = rt("benefit_elig")
        benefit = eb if benefit is none else {lg: f"{benefit[lg]}\n{eb[lg]}" for lg in langs}
        matched = [scheme(i) for i in ss.get("schemes", []) if scheme(i)]
        if matched:
            schemes_v = {lg: "\n".join(REPORT_TEXT[lg]["scheme_line"].format(name=sc["name"][lg], how=sc["how"][lg])
                                       for sc in matched) for lg in langs}
        else:
            schemes_v = rt("schemes_none")
        applied = ss.get("applied")
        if applied and scheme(applied.get("scheme", "")):
            apply_v = rt("action_applied", name=scheme(applied["scheme"])["name"], ref=applied.get("ref", ""))
        elif ss.get("apply_declined") and scheme(ss["apply_declined"]):
            apply_v = rt("apply_declined", name=scheme(ss["apply_declined"])["name"])
        elif matched:
            apply_v = rt("apply_none")

    # complaint / application status checks
    track_v = none
    checks = [x for x in ss.get("status_checks") or [] if isinstance(x, dict) and x.get("ref")]
    filed = [x for x in ss.get("complaints_filed") or [] if isinstance(x, dict) and x.get("ref")]
    if filed:
        action_c = {lg: "\n".join(REPORT_TEXT[lg]["complaint_line"].format(ref=x["ref"], text=x.get("text", ""))
                                  for x in filed) for lg in langs}
        action = action_c if action is none else {lg: f"{action[lg]}\n{action_c[lg]}" for lg in langs}
        cb = rt("benefit_complaint")
        benefit = cb if benefit is none else {lg: f"{benefit[lg]}\n{cb[lg]}" for lg in langs}
    if checks:
        tb = rt("benefit_track")
        benefit = tb if benefit is none else {lg: f"{benefit[lg]}\n{tb[lg]}" for lg in langs}

        def check_line(x, lg):
            if x.get("found") and all(isinstance(x.get(k), dict) for k in ("title", "status", "next")):
                return REPORT_TEXT[lg]["track_line"].format(ref=x["ref"], title=x["title"].get(lg, ""),
                                                            status=x["status"].get(lg, ""),
                                                            next=x["next"].get(lg, ""))
            return REPORT_TEXT[lg]["track_missing"].format(ref=x["ref"])
        track_v = {lg: "\n".join(check_line(x, lg) for x in checks) for lg in langs}

    c = next((x for x in DATA.get("help_centres", []) if x["id"] == ss.get("centre")), None) or nearest_centre()
    office = none
    if c:
        office = join(rt("office_val", name=c["name"], address=c["address"], km=km(c["distance_km"]),
                         hours=c["hours"]),
                      rt("address_sent") if ss.get("address_sent") else None)

    def lab(key):
        return rt(key)

    gender = GENDER_TEXT.get(p.get("gender") or "")
    return {
        "lang": L,
        "title": "KuralVaani — Session Report",
        "title_local": REPORT_TEXT[L]["title"],
        "date_iso": date.today().isoformat(),
        "header": [
            {"label": lab("name"), "value": {lg: p.get("name") or "—" for lg in langs}},
            {"label": lab("age"), "value": {lg: str(p.get("age") or "—") for lg in langs}},
            {"label": lab("gender"), "value": pick(gender) if gender else {lg: "—" for lg in langs}},
            {"label": lab("date"), "value": pick(long_date(date.today().isoformat()))},
            {"label": lab("language"), "value": pick(LANG_TEXT[L])},
        ],
        "items": [
            {"label": lab("benefit"), "value": benefit},
            {"label": lab("status"), "value": status},
            {"label": lab("stakes"), "value": stakes},
            {"label": lab("action"), "value": action},
            {"label": lab("schemes"), "value": schemes_v},
            {"label": lab("apply"), "value": apply_v},
            {"label": lab("track"), "value": track_v},
            {"label": lab("office"), "value": office},
            {"label": lab("follow"), "value": follow},
        ],
        "summary_title": lab("summary"),
        "transcript_title": lab("transcript"),
        "no_turns": lab("no_turns"),
        "speakers": {"user": lab("you"), "agent": lab("agent")},
        "transcript": [{"who": t["who"], "text": t["text"], "en": t.get("en")}
                       for t in st["transcript"] if t.get("lang") in (None, L)],
        "footer": rt("footer"),
    }
