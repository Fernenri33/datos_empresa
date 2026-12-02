"""Readable plain text for generated reports and existing Markdown exports."""
import re


def _inline(text):
    text = re.sub(r'!?\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', text)
    text = re.sub(r'`+([^`]+)`+', r'\1', text)
    for marker in (r'\*\*', '__', '~~'):
        text = re.sub(marker + r'(?=\S)(.+?)(?<=\S)' + marker, r'\1', text)
    text = re.sub(r'(?<!\w)\*(?=\S)(.+?)(?<=\S)\*(?!\w)', r'\1', text)
    text = re.sub(r'(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)', r'\1', text)
    return re.sub(r'\\([\\`*_{}\[\]()#+.!|>-])', r'\1', text)


def to_plain_text(text):
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    result = []
    index = 0
    in_fence = False
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if re.match(r'^(`{3,}|~{3,})', stripped):
            in_fence = not in_fence
            index += 1
            continue
        if in_fence:
            result.append(line)
            index += 1
            continue
        if '|' in line and index + 1 < len(lines):
            separator = lines[index + 1].strip().strip('|')
            if re.fullmatch(r'\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+', separator):
                headers = [_inline(cell.strip()) for cell in re.split(r'(?<!\\)\|', stripped.strip('|'))]
                index += 2
                while index < len(lines) and '|' in lines[index] and lines[index].strip():
                    cells = [_inline(cell.strip()) for cell in re.split(r'(?<!\\)\|', lines[index].strip().strip('|'))]
                    result.append('; '.join(f'{headers[i]}: {cell}' if i < len(headers) else cell for i, cell in enumerate(cells)))
                    index += 1
                result.append('')
                continue
        if re.fullmatch(r'\s*(?:([-*_])\s*){3,}', line) or re.fullmatch(r'\s*=+\s*', line):
            result.append('')
        else:
            line = re.sub(r'^\s{0,3}#{1,6}\s+(.+?)(?:\s+#+\s*)?$', r'\1', line)
            line = re.sub(r'^\s*(?:>\s*)+', '', line)
            line = re.sub(r'^(\s*)[-+*]\s+', r'\1• ', line)
            result.append(_inline(line).rstrip())
        index += 1
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(result)).strip()
