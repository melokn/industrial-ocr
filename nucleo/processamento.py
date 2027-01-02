import cv2
import numpy as np
from .segmentacao import segmentar_cartucho

def _detectar_roi_blister(frame, margem=30, area_minima_relativa=0.0001):
    cinza = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    binarizado = cv2.adaptiveThreshold(cinza, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, blockSize=51, C=15)
    invertida = cv2.bitwise_not(binarizado)
    n_labels, _, stats, _ = cv2.connectedComponentsWithStats(invertida, connectivity=8)
    area_minima = area_minima_relativa * frame.shape[0] * frame.shape[1]
    candidatos = []
    for i in range(1, n_labels):
        x, y, w, h, area = stats[i]
        if area < area_minima:
            continue
        candidatos.append((x, y, w, h))
    if not candidatos:
        return None
    alturas = sorted((c[3] for c in candidatos))
    altura_mediana = alturas[len(alturas) // 2]
    caixas = [(x, y, w, h) for x, y, w, h in candidatos if 0.3 * altura_mediana <= h <= 3 * altura_mediana]
    if not caixas:
        return None
    x0 = max(0, min((c[0] for c in caixas)) - margem)
    y0 = max(0, min((c[1] for c in caixas)) - margem)
    x1 = min(frame.shape[1], max((c[0] + c[2] for c in caixas)) + margem)
    y1 = min(frame.shape[0], max((c[1] + c[3] for c in caixas)) + margem)
    return tuple(map(int, (x0, y0, x1 - x0, y1 - y0)))

def _sobreposicao(a, b):
    x, y, w, h = a
    u, v, largura, altura = b
    intersecao = max(0, min(x+w, u+largura)-max(x, u)) * max(0, min(y+h, v+altura)-max(y,v))
    return intersecao / (w*h + largura*altura - intersecao)

def _propor_regioes(cinza):
    altura, largura = cinza.shape
    mascara = cv2.adaptiveThreshold(cinza, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 51, 9)
    _, _, stats, _ = cv2.connectedComponentsWithStats(mascara, connectivity=8)
    caixas = np.array([(x,y,w,h) for x,y,w,h,area in stats[1:]
                       if 8 <= h <= altura * 0.4 and 0.08 <= w/h <= 1.15
                       and area >= max(10, w*h*0.06)], dtype=np.int32)
    if len(caixas) < 10 or len(caixas) > 2000:
        return []
    centros = caixas[:, :2] + caixas[:, 2:] // 2
    regioes = []
    referencia = 8.0
    while referencia <= caixas[:, 3].max() * 1.4:
        indices = np.flatnonzero((caixas[:, 3] >= referencia*0.70) & (caixas[:, 3] <= referencia*1.40))
        referencia *= 1.35
        if len(indices) < 10:
            continue
        h_ref = float(np.median(caixas[indices, 3]))
        pontos = np.zeros((altura, largura), dtype=np.uint8)
        xy = centros[indices]
        pontos[xy[:, 1], xy[:, 0]] = 255
        tamanho = max(3, int(round(h_ref*1.65)) | 1)
        grupos = cv2.dilate(pontos, cv2.getStructuringElement(cv2.MORPH_RECT, (tamanho,tamanho)))
        _, rotulos = cv2.connectedComponents(grupos, connectivity=8)
        ids = rotulos[xy[:, 1], xy[:, 0]]
        for rotulo in np.unique(ids):
            grupo = caixas[indices[ids == rotulo]]
            if len(grupo) < 10:
                continue
            x,y = grupo[:, :2].min(axis=0)
            direita,baixo = (grupo[:, :2] + grupo[:, 2:]).max(axis=0)
            w,h = direita-x,baixo-y
            h_ref_grupo = float(np.median(grupo[:, 3]))
            if not (1.5 <= w/h <= 3.2 and 2.3 <= h/h_ref_grupo <= 4.6 and 5 <= w/h_ref_grupo <= 12):
                continue
            margem = max(2, round(h_ref_grupo*0.18))
            x0,y0 = max(0,int(x)-margem),max(0,int(y)-margem)
            x1,y1 = min(largura,int(direita)+margem),min(altura,int(baixo)+margem)
            regioes.append((abs(len(grupo)-17), (x0,y0,x1-x0,y1-y0)))
    regioes.sort(key=lambda item:item[0])
    selecionadas = []
    for _, regiao in regioes:
        if any(_sobreposicao(regiao, anterior) >= .85 for anterior in selecionadas):
            continue
        selecionadas.append(regiao)
    return selecionadas if len(selecionadas) <= 12 else []

def detectar_roi_automatico(frame, margem=30, area_minima_relativa=0.0001, tipo_embalagem='cartucho'):
    if tipo_embalagem == 'blister':
        return _detectar_roi_blister(frame, margem, area_minima_relativa)
    cinza = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    altura, largura = cinza.shape
    escala = min(1.0, 1280 / max(altura, largura))
    reduzida = cv2.resize(cinza, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA) if escala < 1 else cinza
    escala_x, escala_y = largura/reduzida.shape[1], altura/reduzida.shape[0]
    validas = []
    for x,y,w,h in _propor_regioes(reduzida):
        x0,y0 = int(x*escala_x),int(y*escala_y)
        x1,y1 = min(largura,int(np.ceil((x+w)*escala_x))),min(altura,int(np.ceil((y+h)*escala_y)))
        roi = (x0,y0,x1-x0,y1-y0)
        if segmentar_cartucho(_binarizar(cinza[y0:y1,x0:x1])) is None:
            continue
        if not validas:
            validas.append(roi)
        elif _sobreposicao(roi, validas[0]) < .65:
            return None
    return validas[0] if validas else None

def preprocessar_imagem(frame, roi=None, tipo_embalagem='cartucho'):
    if roi == 'auto':
        roi = detectar_roi_automatico(frame, tipo_embalagem=tipo_embalagem)
    if roi is not None:
        x, y, w, h = roi
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > frame.shape[1] or y + h > frame.shape[0]:
            raise ValueError('ROI fora dos limites da imagem')
        frame = frame[y:y + h, x:x + w]
    cinza = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return _binarizar(cinza)

def _binarizar(cinza):
    altura = cinza.shape[0]
    if altura < 200:
        fator = 3
    elif altura < 500:
        fator = 2
    else:
        fator = 1
    if fator > 1:
        cinza = cv2.resize(cinza, None, fx=fator, fy=fator, interpolation=cv2.INTER_CUBIC)
    _, binarizado = cv2.threshold(cinza, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binarizado

