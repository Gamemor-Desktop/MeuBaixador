# Contribuindo

Obrigado pelo interesse! Contribuições são bem-vindas.

## Preparando o ambiente

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python meubaixadoryt.py
python -m pytest
```

O app é só para Windows. Os testes rodam no CI (GitHub Actions) a cada push e pull request.

## Antes de abrir um pull request

- Rode `python -m pytest` e confirme que tudo passa.
- Mantenha o estilo do código existente (nomes em português, comentários curtos).
- Lógica nova vai em `nucleo.py` ou `motor.py`, com teste. A interface (`meubaixadoryt.py`) só chama essa lógica.
- Faça mudanças pequenas e focadas, com a descrição do que mudou e por quê.
- **Não inclua vídeos, músicas ou links para conteúdo protegido por direitos autorais** no repositório, nos testes, nas issues ou nos prints. Os testes usam um vídeo gerado na hora pelo ffmpeg, servido localmente.
- Não proponha funções para burlar proteções (DRM, conteúdo pago, vídeos privados ou de membros). Esses pedidos serão fechados.

## Reportando bugs

Use a aba Issues e inclua: versão do Windows, versão do app, versão do motor (em **Configurações**), o que você fez e o que aconteceu. Antes, tente **Configurações → Atualizar agora**: a maioria dos erros de download se resolve assim. Se possível, anexe o trecho relevante do `meubaixadoryt.log`, sem dados pessoais.
