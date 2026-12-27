# OCR-EMS — Inspeção de codificação de embalagens

[English](README.md) · [Testes automatizados](https://github.com/melokn/ocr-ems/actions/workflows/tests.yml)

Protótipo de visão computacional para inspeção de lote, data de fabricação e validade impressos em embalagens secundárias farmacêuticas (cartuchos). Combina OpenCV, comparação de templates de caracteres, aprendizado assíncrono auxiliado pelo Tesseract e uma interface homem-máquina (IHM) local voltada para telas touchscreen.

**Estado:** protótipo de software funcional com modo de simulação. Projetado para Raspberry Pi 4, ainda sem implantação ou validação em uma linha industrial.

## Motivação

O projeto surgiu a partir de dois incidentes observados no ambiente de produção farmacêutica, relatados com base na experiência de trabalho, sem identificar as pessoas ou os equipamentos envolvidos.

- **Codificação incorreta da embalagem secundária:** um lote foi iniciado com uma codificação diferente da descrita na ordem de produção. A divergência passou despercebida durante a liberação e a operação da linha, sendo identificada apenas na conferência final. Cerca de quatro horas de produção, aproximadamente 8.000 unidades, exigiram retrabalho da embalagem secundária. O episódio também trouxe consequências profissionais graves para a equipe envolvida.
- **Codificação incorreta da embalagem primária após manutenção:** em outra ocasião, um inkjet foi reiniciado acidentalmente durante uma intervenção de manutenção. Ao reconfigurar o equipamento, foi inserido um código incorreto, que não foi detectado na retomada do processo. A divergência foi identificada em menos de uma hora, limitando o volume de retrabalho.

Os dois incidentes ilustram por que a conferência da codificação apenas no início do processo é insuficiente: erros também podem ser introduzidos durante a produção. O objetivo é explorar a inspeção contínua, unidade por unidade, como uma camada adicional de verificação, sem substituir os procedimentos de qualidade existentes.

A iniciativa original partiu de um mecânico de manutenção, que procurou Gabriel Melo, estudante de Engenharia de Software e operador de produção, para discutir uma solução de visão computacional. Gabriel assumiu o desenvolvimento do software. Embora o segundo incidente envolvesse blisters, o foco deste protótipo são os cartuchos, cuja codificação segue uma estrutura previsível de três linhas.

## Funcionalidades

- IHM local com Flask para operação, cadastro de receita, histórico, diagnóstico e treinamento.
- Segmentação óptica de caracteres considerando as três linhas esperadas.
- Reconhecimento por templates restrito à classe esperada (letra ou dígito).
- Sugestões assíncronas do Tesseract para caracteres incertos, submetidas à revisão manual antes de entrar na biblioteca ativa.
- Deduplicação, limite de exemplos por caractere e arquivamento na substituição manual.
- Validação do lote, fabricação e validade em relação à receita.
- Persistência das inspeções e das imagens processadas disponíveis em SQLite.
- Atualização da IHM por Server-Sent Events (SSE).
- Simulação de aprovações, reprovações e temporização ajustável de rejeição, sem hardware.

## Arquitetura

```mermaid
flowchart LR
    S["Disparo do sensor / câmera"] --> O["Pipeline OCR"]
    F["Envio de imagem de treinamento"] --> O
    O --> V["Validação da receita"]
    V -->|"Modo treinamento"| U
    V -->|"Modo operação"| I["Resultado da inspeção"]
    O -. "Caracteres incertos" .-> Q["Fila de aprendizado limitada"]
    Q --> T["Worker Tesseract"]
    T --> C["Candidatos pendentes"]
    C --> H["Revisão manual"]
    H --> L["Biblioteca ativa"]
    L --> O
    I --> D[("Histórico SQLite")]
    I --> R["Temporizador de rejeição simulada"]
    D --> A["Flask REST + SSE"]
    R --> A
    A --> U["Chromium kiosk / touchscreen"]
    U --> A
    U --> H
```

O fluxo com sensor e câmera existe como protótipo; sua integração industrial e o acionamento físico de rejeição não foram implementados. O envio de imagens de treinamento executa o OCR com a operação pausada, sem criar registros de inspeção de produção.

| Componente | Responsabilidade |
| --- | --- |
| [`kiosk.py`](kiosk.py) | Rotas Flask, receita, sensor, temporização simulada e persistência |
| [`web/index.html`](web/index.html) | IHM touchscreen, JavaScript, REST e EventSource |
| [`ocr.py`](ocr.py) | Orquestração do pipeline OCR |
| [`nucleo/captura.py`](nucleo/captura.py) | Captura de imagens da webcam |
| [`nucleo/processamento.py`](nucleo/processamento.py) | Região de interesse (ROI) e pré-processamento |
| [`nucleo/segmentacao.py`](nucleo/segmentacao.py) | Segmentação de linhas e caracteres |
| [`nucleo/reconhecimento.py`](nucleo/reconhecimento.py) | Reconhecimento de caracteres e decisão de fallback |
| [`nucleo/biblioteca.py`](nucleo/biblioteca.py) | Armazenamento, cache e deduplicação de templates |
| [`nucleo/aprendizado.py`](nucleo/aprendizado.py) | Fila em segundo plano e revisão de candidatos |
| [`nucleo/tesseract.py`](nucleo/tesseract.py) | Reconhecimento individual pelo Tesseract |
| [`nucleo/validacao.py`](nucleo/validacao.py) | Validação do lote e das datas |

O ponto de entrada da IHM é `kiosk.py`.

## OCR e aprendizado incremental

A estrutura dos cartuchos é composta por uma linha de lote e duas linhas de datas. Exemplo com dados fictícios:

```text
L5A1234
F 0127
V 0129
```

A IHM permite informar os valores sem as letras iniciais (L/F/V por padrão), inserindo automaticamente os prefixos configurados. Atualmente são aceitos prefixos alternativos de **uma letra**, não expressões internacionais completas.

O reconhecimento utiliza caracteres normalizados e pontuações de similaridade do OpenCV:

| Pontuação | Comportamento |
| --- | --- |
| ≥ 0,80 | Aceita o caractere reconhecido para a posterior validação da receita |
| ≥ 0,40 e < 0,80 | Reprova o reconhecimento e tenta enfileirar o caractere para revisão via Tesseract em segundo plano |
| < 0,40 | Reprova o reconhecimento sem fallback |

Essas pontuações são limiares de similaridade, não probabilidades calibradas. Um caractere aceito não aprova automaticamente a embalagem: os dados completos precisam corresponder à receita. Um caractere incerto nunca é aprovado retroativamente pelo Tesseract. No treinamento, também é possível enfileirar caracteres quando a biblioteca da classe correspondente estiver vazia.

Uma fila limitada (32 itens, com até 500 candidatos pendentes armazenados) e um worker em segundo plano separam o Tesseract da decisão de inspeção. A biblioteca mantém até cinco exemplos ativos por caractere; candidatos com similaridade ≥ 0,95 em relação a um exemplo existente são tratados como duplicatas. Quando a biblioteca de um caractere está cheia, a revisão manual permite selecionar um exemplo para substituição e arquiva o antigo. Nenhum candidato é promovido automaticamente.

Uma biblioteca incompleta pode confundir caracteres visualmente semelhantes ou deixar de sugerir novos caracteres. Os limiares, a segmentação e a precisão do reconhecimento ainda exigem avaliação com uma base representativa e independente.

## Execução local

### Pré-requisitos

- Python 3.11 ou superior.
- Executável do Tesseract OCR instalado separadamente para o treinamento (disponível no PATH ou configurado via `TESSERACT_CMD`).
- A simulação não exige Raspberry Pi, sensor ou câmera.

Clone a branch de desenvolvimento enquanto ela contém a implementação atual da IHM:

```bash
git clone https://github.com/melokn/ocr-ems.git
cd ocr-ems
git switch feature/raspberry-kiosk
python -m venv .venv
```

**Linux / macOS**

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
OCR_SIMULATION=1 python kiosk.py
```

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:OCR_SIMULATION = "1"
python kiosk.py
```

Acesse [http://127.0.0.1:5000](http://127.0.0.1:5000).

### Demonstração

1. Em **Receita**, escolha Cartucho e informe o lote fictício `5A1234`, fabricação `0127` e validade `0129`. Salve a receita.
2. Em **Operação**, inicie a operação e simule um cartucho aprovado e outro reprovado. Observe os contadores, o histórico e o diagnóstico da rejeição simulada.
3. Pause a operação antes de editar a receita ou enviar imagens para treinamento.
4. Em **Treinamento**, envie uma imagem JPEG ou PNG autorizada e corretamente orientada (até 8 MB). Revise os caracteres candidatos, corrija seus rótulos se necessário e aprove ou descarte.

A simulação de aprovação/reprovação não executa OCR; o envio de imagens de treinamento executa o pipeline real de reconhecimento. Para obter resultados significativos, é necessário montar uma biblioteca ativa e representativa de templates. Para os experimentos iniciais, utilize a região da codificação recortada e orientada. Dados de treinamento e imagens reais de fabricação devem permanecer locais e não devem ser publicados sem autorização.

### Kiosk no Raspberry Pi (alvo planejado)

Instale as dependências Python, o Tesseract e o Chromium no Raspberry Pi OS. Com o Flask em execução local, abra o Chromium em modo kiosk:

```bash
chromium --kiosk http://127.0.0.1:5000
```

O nome do executável pode variar conforme o sistema. A inicialização automática pode ser configurada após validação manual. Consulte [KIOSK.md](KIOSK.md) para os detalhes do protótipo. Não conecte sensores industriais diretamente aos GPIOs do Raspberry Pi nem utilize o software para controlar máquinas.

## Comunicação e temporização

O frontend envia comandos via REST (receita, iniciar/pausar e simulação). Ele utiliza EventSource para assinar `GET /api/events`. O Flask compara snapshots do estado aproximadamente a cada 150 ms e envia um evento SSE quando há alteração; o SQLite conserva o histórico das inspeções. O SSE não constitui uma fila durável de eventos por cartucho.

O temporizador de rejeição utiliza tempo monotônico contado desde o disparo da inspeção, com atraso e duração do pulso ajustáveis. Os valores iniciais (1.100 ms e 100 ms) são ilustrativos. Um pulso simulado atrasado ou sobreposto pode gerar uma falha e pausar o software. **Não existe acionamento pneumático físico.**

O cenário de operação pretendido considera cerca de 2.000–2.500 cartuchos/hora, velocidade de esteira de 25–30 m/min e distância de 50–60 cm entre câmera e rejeição. São parâmetros de projeto, não resultados de desempenho medidos.

## Testes e integração contínua

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

Cobertura opcional:

```bash
python -m pytest --cov=nucleo --cov-report=term-missing
```

Os [testes unitários existentes](tests/unitarios/test_validacao.py) abrangem cenários de validação. O [GitHub Actions](.github/workflows/tests.yml) executa o pytest com Python 3.11 em pushes e pull requests. A suíte atual é limitada e não comprova confiabilidade industrial de ponta a ponta.

## Limitações e próximos passos

- [x] Refatoração do pipeline OCR e segmentação com estrutura fixa.
- [x] IHM local, receita, persistência, simulação e SSE.
- [x] Aprendizado assíncrono e revisão manual de candidatos.
- [x] Testes unitários iniciais e integração contínua.
- [ ] Expandir a biblioteca de templates e avaliar com uma base independente de imagens rotuladas.
- [ ] Medir precisão de reconhecimento, falsas aprovações/reprovações e latência de ponta a ponta no dispositivo alvo.
- [ ] Validar a captura em movimento e sob diferentes condições de iluminação (global shutter é uma opção de câmera).
- [ ] Validar integração do sensor, rastreamento dos cartuchos e temporização da rejeição em hardware autorizado.
- [ ] Expandir testes automatizados, tratamento de falhas, controle de acesso, trilha de auditoria e retenção de dados.
- [ ] Obter todas as aprovações industriais e farmacêuticas aplicáveis antes de qualquer implantação.

Este é um projeto pessoal de portfólio, não um sistema aprovado para produção. Não substitui inspeções de qualidade autorizadas, dispositivos de segurança de máquinas ou validação regulamentada.
