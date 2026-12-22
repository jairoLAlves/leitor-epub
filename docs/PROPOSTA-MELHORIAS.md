# Proposta de melhorias — leitor EPUB

Preparada em 2026-12-13 a partir da lista de melhorias do autor e da
leitura do código atual. Nada aqui foi implementado ainda; é a proposta
para priorizar. O zip não foi refeito.

## O que o código já tem (e o que falta de verdade)

- **Usuário:** `models/user.py` só tem `email`, `password_hash`, `role`,
  `is_active`. O rótulo na tela é `email (role)` (`static/reader.js`).
- **Sumário:** já vem do TOC real do EPUB (nav/NCX, hierárquico), mas o clique
  descarta o fragmento `#âncora` (`spineIndexForHref` corta no `#`) e abre o
  capítulo do começo. O contador e os títulos seguem o spine (arquivos), não
  os capítulos do sumário.
- **Paginação:** modo paginado por colunas CSS já existe e conta as páginas
  **só do capítulo atual** (`scrollWidth / pageWidth`). As setas do rodapé
  (`prev-chapter`/`next-chapter`) pulam de capítulo; paginar só por teclado
  ou swipe. O progresso salvo é `spine_index + page_index`, que quebra quando
  fonte/tela mudam. O percentual pesa todos os capítulos igual.
- **Seleção:** a barra de seleção só tem "Anotar seleção". A tabela
  `annotations` já guarda `text_excerpt`, `note`, `color` e um campo `cfi`
  ainda não usado — mas o destaque **não é pintado de volta no texto**, só
  aparece na lista lateral.
- **Tradutor e e-mail:** não existem neste app. O tradutor local
  (MarianMT/CTranslate2 + cache Redis) é do Módulo 10 do livro de Python;
  não há configuração SMTP em `config.py` nem no `podman-compose.yml`.

## Fase 1 — ganhos rápidos (sem serviço novo)

1. **Nome/apelido no lugar do e-mail** (pequeno)
   Migration: `first_name`, `last_name`, `nickname` (todos nullable para não
   quebrar a conta admin existente). `GET/PATCH /api/me`; rótulo mostra
   apelido → nome → e-mail. Editar apelido na tela de configurações.
2. **Sumário por capítulos/tópicos de verdade** (médio)
   Respeitar a âncora: abrir o capítulo e rolar/paginar até o fragmento.
   Título e contador a partir do item do TOC ativo, não do arquivo do spine.
   Arquivos do spine fora do TOC (capa, folha de rosto) agrupados ou ocultos
   do contador. Fallback quando não há TOC: título do primeiro heading do
   capítulo, não "Capítulo N".
3. **Barra de seleção completa, parte local** (médio)
   Botões: **Nota**, **Destaque** (cores), **Ouvir** (Web Speech API já,
   voz própria Piper/Kokoro depois). Para o destaque voltar pintado no texto,
   guardar âncora estável: índice do bloco JSONB + offsets de início/fim
   (usar o campo `cfi` ou colunas novas), não só o trecho solto.

## Fase 2 — paginação profissional

4. **Duas folhas lado a lado + setas de página** (médio)
   Em tela larga, `column-count: 2` com a dobra no meio; em tela estreita,
   uma folha. Setas do rodapé passam a paginar (e só viram capítulo na
   última página), mantendo teclado/swipe. Capa e páginas com imagem grande
   ocupam a folha inteira.
5. **Quantidade real de páginas do livro inteiro** (médio/grande)
   Não dá para medir sem renderizar tudo; o caminho honesto é estimar e
   calibrar: caracteres por capítulo já estão no JSONB; mede-se páginas
   reais do capítulo aberto na fonte/tela atuais e projeta-se o total.
   Cache da estimativa por (livro, fonte, tamanho, espaçamento, largura) no
   `localStorage`/Redis. Mostrar como "pág. X de ~Y" enquanto for estimativa.
   Junto: progresso salvo por fração/âncora de bloco, não só `page_index`,
   para retomar no mesmo trecho ao mudar a fonte; percentual por caracteres,
   não por capítulos iguais.

## Fase 3 — cadastro profissional e tradutor (depende de decisão)

6. **Cadastro com nome, sobrenome e código de confirmação** (médio)
   `email_verified_at` na tabela; código de 6 dígitos guardado com hash no
   Redis, TTL de 10 min, limite de tentativas e reenvio (o rate limit já
   existe em `services/ratelimit.py`). Conta admin atual entra como já
   verificada na migration. **Decisão necessária:** precisa de um SMTP
   configurado (não existe hoje) — ou, para uso só local, deixar a
   confirmação opcional atrás de uma flag `REQUIRE_EMAIL_VERIFICATION`,
   com Mailpit no compose para testar sem enviar e-mail de verdade.
7. **Traduzir na seleção** (grande)
   Trazer o serviço do Módulo 10 (MarianMT via CTranslate2 int8, EN↔PT)
   como serviço separado no compose, com cache de tradução no Redis
   (hash do trecho). Popover da seleção: tradução + Ouvir + salvar como
   nota/destaque. **Decisão necessária:** rodar o modelo local (download de
   centenas de MB, roda na CPU) ou começar só com Ouvir e deixar o
   Traduzir para depois.

## Ideias extras para a conversa

- **Busca dentro do livro** usando o JSONB + índice GIN que já existem.
- **Lista de vocabulário**: destaques traduzidos viram cartões de revisão.
- **Exportar anotações** em Markdown, por livro.
- **Backup/restauração** num comando só (pgdata + `data/books` + `.env`).
- **Prateleiras/tags** na biblioteca e edição de capa/metadados.
- **Estatísticas de leitura** simples: tempo e páginas por dia.

## Ordem sugerida

Fase 1 inteira primeiro (resolve nome, sumário e seleção sem serviço novo),
depois a Fase 2 (duas folhas + páginas reais, que se apoiam uma na outra),
e a Fase 3 quando você decidir SMTP e tradutor local. Cada fase entra com
migration + testes e verificação no seu Fedora, como foi até aqui.
