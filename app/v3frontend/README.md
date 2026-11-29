# Bolão da Esplanada V3.0 — frontend modular demonstrativo

Referência GER-048: protótipo aprovado. Abra `index.html` após extrair todo o ZIP. Não há backend, autenticação ou persistência real; não publicar como competição operacional.

## Organização
- `templates/base.html` é a composição Jinja2 das 24 telas originais. Os componentes e as telas mantêm o HTML aprovado.
- `static/css/` mantém a ordem original da cascata. `admin.css` é reservado.
- `static/js/` mantém scripts clássicos e a ordem original de execução. Não converter para ES modules sem adaptar escopo e inicialização.
- Templates com comentário “Planejado” não são carregados. Os módulos JS reservados também não são carregados.
- `static/brand/logo-primary.svg` é o símbolo extraído do HTML; não é um novo manual de marca. Outras variantes, ícones, fontes, capa e PWA não foram produzidos.

## FastAPI
Montar a pasta static e renderizar `base.html` com Jinja2, fornecendo asset_prefix adequado ao caminho de montagem. Manter rota de demonstração independente. O arquivo de entrada local é gerado com `python build_preview.py` (requer Jinja2). Não substituir rotas de produção nem usar dados reais nesta demonstração. Integração das APIs e controles reais depende de trabalho e homologação separados.

## Verificações
Comparação automatizada do HTML renderizado com o aprovado (ignorando referências de recursos e whitespace), CSS concatenado idêntico e JS concatenado equivalente ignorando whitespace. A divisão em arquivos preserva ordem.

## Pendências
Login, cadastro, páginas legais completas, módulos administrativos ausentes, API, autosave real, ativos adicionais da marca e PWA não são entregues como implementados. A estrutura não significa conclusão funcional.


## GER-052-A — Integração ao backend

A rota `/v3` renderiza os templates preservados por Jinja2. Os estilos originais são servidos em `/v3-assets`. A integração real das funções existentes utiliza `static/js/v3-integration.js`, enquanto as telas de demonstração futuras permanecem fora do escopo. O acesso à rota não altera a interface `/` da RC-04. Requer homologação funcional e visual antes de promover para lançamento.
