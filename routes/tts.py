# routes/tts.py
from flask import Blueprint, request, Response, jsonify
from gtts import gTTS
import io

tts_bp = Blueprint('tts', __name__)

@tts_bp.route('/tts', methods=['POST'])
def tts_api():
    try:
        data = request.json
        text = data.get('text', '')
        lang = data.get('lang', 'en')

        if not text:
            return jsonify({'error': 'No text provided'}), 400

        # Language code mapping: frontend code -> gTTS required code
        # gTTS uses 'zh-cn' for Chinese, 'ms' for Malay
        lang_map = {
            'zh': 'zh-cn',
            'my': 'ms',
            'en': 'en',
            'ja': 'ja',
            'ko': 'ko',
            'es': 'es',
            'fr': 'fr',
            'de': 'de',
            'it': 'it'
        }
        # If not in mapping, use original value, fallback to English if error
        target_lang = lang_map.get(lang, lang)

        # Call Google TTS
        tts = gTTS(text=text, lang=target_lang)

        # Write audio to memory file instead of saving to disk
        fp = io.BytesIO()
        tts.write_to_fp(fp)
        fp.seek(0)

        # Return audio stream directly (MIME type: audio/mpeg)
        return Response(fp.read(), mimetype='audio/mpeg')

    except Exception as e:
        print(f"TTS Error: {e}")
        return jsonify({'error': str(e)}), 500