"""H3 Image Prompt Assistant – local Image Edit prompt helper."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json
import re
import socket
import threading
import urllib.request
import urllib.error
import webbrowser

ROOT = Path(__file__).resolve().parent
HOST = '127.0.0.1'

EDIT_FRAMING_CHOICES = {
    'close-up portrait': 'The final image is a tight close-up of the main subject from <Picture 1>. A detail explicitly targeted by the framing fills most of the image. When no detail is targeted and the subject is a person, the complete head, face, neck, and just the tops of the shoulders are visible, with the lower edge above the chest. For other subjects without a specified detail, one recognizable feature of the original subject fills most of the image. Only a little of the surroundings is visible near the edges.',
    'upper-body composition': 'Reframe the main subject in <Picture 1> to show its upper portion. For a person, show the complete head through the waist. For other subjects, frame the upper portion using the shape of the original subject.',
    'full-body composition': 'Reframe the main subject in <Picture 1> so its entire visible silhouette fits in the final frame. For a person, show the full figure from the top of the head to both feet. For other subjects, include the whole subject from edge to edge. Pull back and extend the view as needed to reveal parts cropped out of the source image.',
    'wide establishing composition': 'The final image is a wide shot with the entire main subject from <Picture 1> visible at a small scale within the frame. For a person, the full figure is visible from the top of the head to both feet, with clear ground below the feet. For other subjects, the whole outline is visible with space around it. Extend the view beyond the source crop as needed. The surrounding environment occupies most of the image.',

}


# Styles are applied to the ENTIRE image, independent of framing.
EDIT_STYLE_INSTRUCTIONS = {
    'photo': 'Render Image 1 as a lifelike photograph, with realistic surface textures, natural lighting, and coherent shadows across the scene.',
    'anime': 'Redraw Image 1 as a Japanese 2D anime frame, with clean character linework and cel shading, and a hand-painted anime background with simplified shapes and painted lighting.',
    'manga': 'Redraw Image 1 as monochrome manga ink art, with varied line weights, black ink accents, and fine hatching or screentone for shadows in the subject and the scenery.',
    'watercolor': 'Paint Image 1 as a traditional watercolor on textured paper, with layered transparent washes, soft pigment blooms, and subtle paper grain visible through the lighter areas.',
    'oil': 'Repaint the entire image as an expressive oil painting on canvas. Build the face with broad, visible brushstrokes and simplified planes of warm and cool color. Render skin details as painted shapes, with soft edges in the shadows and selective thick paint on the highlights. Use loose brushwork for the hair, clothing, and background. Preserve the subject’s likeness, expression, pose, and framing.',
    'pencil_mono': 'Redraw Image 1 as a monochrome graphite drawing on textured paper. Build shadows with layered hatching and crosshatching, leave the paper visible in highlights, and vary the pressure of the pencil lines.',
    'pencil_color': 'Redraw Image 1 with layered colored-pencil strokes on textured paper. Build shadows with overlapping strokes and show the tooth of the paper in lighter passages.',
    'pixel': 'Convert Image 1 to bold retro game pixel art with large, clearly visible square pixel blocks throughout the whole image, a limited color palette, hard pixel edges and no smooth gradients or anti-aliasing. Make individual pixels easy to see at normal viewing size.',
    'ukiyoe': 'Render Image 1 as an expressive Edo-period ukiyo-e woodblock print in the tradition of Sharaku and Utamaro portraiture, with deliberately stylized and exaggerated facial features, bold ink contours, flat color areas, and traditional woodblock-print texture. Avoid modern anime aesthetics.',
    'nihonga': 'Repaint the entire image as a Nihonga painting on washi paper. Render the background and clothing as distinct, layered fields of matte mineral pigment with visible fine grains of color and clearly defined shapes. Use delicate sumi-ink contours for the subject and soft, opaque gofun white for the lightest accents. Preserve the subject’s likeness, expression, pose, and original framing.',
    'clay': 'Rebuild Image 1 as a handcrafted stop-motion clay miniature. Sculpt the subjects and scenery in rounded clay shapes with matte surfaces, visible seams, and subtle fingertip impressions. Light the scene like a miniature set.',
    'pixel_standard': 'Render Image 1 as pixel art with fine, clearly visible square pixels, clean step-shaped edges, and enough color variation to retain texture and shading.',
}


def selected_style_instruction(data):
    return EDIT_STYLE_INSTRUCTIONS.get(str(data.get('purpose', '')).strip(), '')


def t2i_style_instruction(style):
    instruction = EDIT_STYLE_INSTRUCTIONS[style]
    # Share the rendering details, omitting commands tied to an existing image.
    instruction = re.sub(r' Preserve the subject’s likeness, expression, pose, and (?:original )?framing\.$', '', instruction)
    return re.sub(
        r'^(?:Render|Redraw|Paint|Convert|Rebuild) Image 1|^Repaint the entire image',
        'Create the image', instruction,
    )


REFERENCE_LABEL = re.compile(r'(?:参照)?画像[ \t]*([0-9０-９]+)|<?(?:Picture|Image)[ \t]+([0-9]+)>?', re.I)


def normalize_reference_label(match):
    number = int(match.group(1) or match.group(2))
    return f'<Picture {number}>'


def selected_frame_instruction(data):
    return EDIT_FRAMING_CHOICES.get(str(data.get('frame', '')).strip(), '')


def free_port():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


RATIOS = ('1:1', '5:4', '4:3', '3:2', '16:9', '21:9', '4:5', '3:4', '2:3', '9:16')


def generate_caption(model, instruction, *, mode='t2i', ratio='', reference_roles=None, release_model=True):
    ratio_key = 'target_aspect_ratio' if mode == 'edit' else 'aspect_ratio'
    ratio_format = {'type': 'string'}
    if mode == 'edit':
        ratio_format['pattern'] = '^[1-9][0-9]*:[1-9][0-9]*$'
    else:
        ratio_format['enum'] = [ratio] if ratio else sorted(RATIOS)
    output_format = {
        'type': 'object',
        'properties': {
            'expanded_caption': {'type': 'string'},
            ratio_key: ratio_format,
        },
        'required': ['expanded_caption', ratio_key],
        'additionalProperties': False,
    }
    system = (ROOT / f'{mode}_system.txt').read_text(encoding='utf-8')
    task = (ROOT / f'{mode}_task.txt').read_text(encoding='utf-8')
    if mode == 'edit':
        # The upstream system and task nodes use different names for the ratio.
        system = system.replace('expanded_caption and aspect_ratio.', 'expanded_caption and target_aspect_ratio.')
    if reference_roles:
        output_format['properties']['reference_roles'] = {
            'type': 'object',
            'properties': {label: {'type': 'string'} for label in reference_roles},
            'required': list(reference_roles),
            'additionalProperties': False,
        }
        output_format['required'].append('reference_roles')
        system = (
            'Return a single valid JSON object matching the supplied schema. '
            'Treat the user-provided reference roles as text descriptions. '
            'Do not claim to have inspected any images or invent reference features.'
        )
        task = task.split('Final output contract:', 1)[0].replace('the one\nrequired two-key JSON object', 'the required JSON object')
        task += (
            '\nReturn expanded_caption as one fluent English paragraph describing the new scene, '
            'including the subject count, placements and constraints. Return aspect_ratio as requested '
            'by the canvas policy. Return reference_roles with one value for each exact supplied key. '
            'Each value must faithfully translate its own role into English, including position and '
            'features to retain. Keep these roles distinct. Put the picture markers in the role keys; '
            'the app will attach them to the caption. Never describe the markers as visible lettering.\n'
            'Input: {input text}\n'
        )
        instruction += '\nReference roles: ' + json.dumps(reference_roles, ensure_ascii=False)
    request = urllib.request.Request(
        'http://127.0.0.1:11434/api/chat',
        data=json.dumps({
            'model': model, 'stream': False, **({'keep_alive': 0} if release_model else {}),
            'think': False, 'format': output_format,
            'messages': [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': task.replace('{input text}', instruction)},
            ],
            'options': {
                'num_ctx': 16384, 'num_predict': 8192,
                'temperature': 1, 'top_k': 20, 'top_p': 0.95,
            },
        }, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        content = json.load(response)['message']['content']
    try:
        result = json.loads(content)
    except (ValueError, TypeError) as exc:
        raise ValueError('Ollamaの応答をJSONとして読み取れませんでした。同じモデルで再試行できます。') from exc
    if (not isinstance(result, dict) or set(result) != set(output_format['required'])
            or not isinstance(result['expanded_caption'], str) or not result['expanded_caption'].strip()
            or not isinstance(result[ratio_key], str)
            or not re.fullmatch('[1-9][0-9]*:[1-9][0-9]*', result[ratio_key])
            or (mode == 't2i' and result[ratio_key] not in ratio_format['enum'])):
        raise ValueError('Ollamaの応答に有効な英文または縦横比がありません。')
    if reference_roles:
        translated = result.pop('reference_roles')
        if (not isinstance(translated, dict) or set(translated) != set(reference_roles)
                or any(not isinstance(value, str) or not value.strip() for value in translated.values())):
            raise ValueError('参照画像の役割を英訳できませんでした。再生成してください。')
        roles = ' '.join(
            f'{label}: {translated[label].strip().rstrip(".")}.'
            for label in reference_roles
        )
        result['expanded_caption'] = roles + ' ' + result['expanded_caption'].strip()
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def reply(self, status, content):
        raw = json.dumps(content,ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def receive(self):
        count = int(self.headers.get('Content-Length', '0'))
        if count < 0 or count > 100000:
            raise ValueError('入力が大きすぎます')
        return json.loads(self.rfile.read(count))
    def do_GET(self):
        if self.path == '/api/models':
            try:
                with urllib.request.urlopen('http://127.0.0.1:11434/api/tags',timeout=5) as response:
                    payload = json.load(response)
                names = sorted({x['name'] for x in payload.get('models',[]) if isinstance(x,dict) and x.get('name')}, key=str.casefold)
                return self.reply(200,{'models':names})
            except Exception:
                return self.reply(502,{'error':'Ollamaに接続できません。Ollamaを起動してください。'})
        if self.path in ('/', '/index.html', '/t2i.html'):
            page = 't2i.html' if self.path in ('/', '/t2i.html') else 'index.html'
            raw = (ROOT / page).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        else:
            self.send_error(404)
    def do_POST(self):
        try:
            if self.path == '/api/t2i':
                request = self.receive()
                release_model = request.get('release_model', True)
                if not isinstance(release_model, bool):
                    return self.reply(400, {'error': 'モデルの自動解放はONかOFFを指定してください。'})
                model = str(request.get('model', '')).strip()
                instruction = str(request.get('instruction', '')).strip()
                if not model or not instruction:
                    return self.reply(400, {'error': 'モデルと生成指示を入力してください。'})
                ratio = request.get('ratio', '')
                if not isinstance(ratio, str) or (ratio and ratio not in RATIOS):
                    return self.reply(400, {'error': 'アスペクト比を確認してください。'})
                style = request.get('style', '')
                if not isinstance(style, str) or (style and style not in EDIT_STYLE_INSTRUCTIONS):
                    return self.reply(400, {'error': '画風を確認してください。'})
                if style:
                    instruction += '\nRequested rendering style: ' + t2i_style_instruction(style)
                references = request.get('references', '')
                if not isinstance(references, str):
                    return self.reply(400, {'error': '参照画像の役割をテキストで入力してください。'})
                reference_roles = {}
                for line in references.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    match = REFERENCE_LABEL.match(line)
                    role = line[match.end():].lstrip(' :：\t') if match else ''
                    if not role or normalize_reference_label(match) == '<Picture 0>':
                        return self.reply(400, {'error': '各行を「参照画像1：役割」の形式で入力してください。'})
                    label = normalize_reference_label(match)
                    if label in reference_roles:
                        return self.reply(400, {'error': '同じ番号の役割は1行にまとめてください。 ' + label})
                    reference_roles[label] = role
                return self.reply(200, generate_caption(
                    model, instruction, ratio=ratio, reference_roles=reference_roles,
                    release_model=release_model,
                ))
            if self.path != '/api/ollama':
                return self.reply(404,{'error':'APIが見つかりません'})
            req = self.receive()
            release_model = req.get('release_model', True)
            if not isinstance(release_model, bool):
                return self.reply(400, {'error': 'モデルの自動解放はONかOFFを指定してください。'})
            model = str(req.get('model','')).strip()
            data = req.get('data',{})
            if not model or not isinstance(data,dict):
                return self.reply(400,{'error':'モデルと入力内容を確認してください'})
            if data.get('mode', 'edit') != 'edit':
                return self.reply(400, {'error': '画像編集の入力を確認してください。'})

            instruction = str(data.get('subject', '')).strip()
            if not instruction:
                return self.reply(400, {'error': '編集指示を入力してください。'})
            fields = (
                ('Reference roles in Picture order', 'refs'),
                ('Additional changes', 'changes'),
                ('Explicit preservation requirements', 'preserve'),
                ('Exact text to render, with original spelling and line breaks', 'literal'),
            )
            lines = [f'User Editing Instruction: {json.dumps(instruction, ensure_ascii=False)}',
                     'User Aspect Ratio Selection: adaptive']
            for label, key in fields:
                value = str(data.get(key, '')).strip()
                if value:
                    lines.append(f'{label}: {json.dumps(value, ensure_ascii=False)}')
            framing = selected_frame_instruction(data)
            style = selected_style_instruction(data)
            if style:
                if framing:
                    style = re.sub(r', pose, and (?:original )?framing\.$', ', and pose.', style)
                style = re.sub(r' Preserve the subject’s likeness, expression, (?:and pose|pose, and (?:original )?framing)\.$', '', style)
                style = style.replace('Image 1', 'the finished image')
                lines.append('Final image style: ' + json.dumps(style, ensure_ascii=False))
            result = generate_caption(model, '\n'.join(lines), mode='edit', release_model=release_model)
            prompt = result['expanded_caption'].strip()
            if framing:
                prompt = framing + ' ' + prompt.lstrip()
            return self.reply(200, {'prompt': prompt})
        except urllib.error.HTTPError as e:
            return self.reply(502,{'error':f'接続先エラー HTTP {e.code}。モデル名やネット接続を確認してください。'})
        except Exception as e:
            return self.reply(502,{'error':str(e)})

if __name__ == '__main__':
    port=free_port()
    url=f'http://{HOST}:{port}/'
    print('H3 Image Prompt Assistant:',url,flush=True)
    threading.Timer(0.6,lambda:webbrowser.open(url)).start()
    ThreadingHTTPServer((HOST,port),Handler).serve_forever()
