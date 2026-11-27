# Linguagem humana

Objetivo: o post soar como a pessoa que o assina, com fatos dela e frases dela. O script `scripts/revisar_texto.py` aponta vicios comuns de texto generico, mas nao prova se um texto foi ou nao escrito por IA e nao reescreve nada. Quem decide o que fica e a pessoa.

## Antes de escrever
- Peca duas ou tres frases que a pessoa escreveu do jeito dela (um post antigo, uma mensagem). Copie o tom: palavras curtas ou tecnicas, formal ou solto, "voce" ou "a gente".
- Peca o detalhe real: o que quebrou, quanto tempo levou, o que ela aprendeu. Nunca invente historia, numero ou resultado para o texto parecer vivido. Se faltar detalhe, pergunte ou escreva menos.

## Como revisar
1. Salve o rascunho num arquivo de texto fora do repositorio e rode `python scripts/revisar_texto.py arquivo.txt`.
2. Para cada achado, reescreva o trecho com o fato concreto no lugar da frase generica. Se nao houver fato, corte a frase.
3. Rode de novo ate nao sobrar achado que voce queira manter. Um achado mantido de proposito e aceitavel, desde que a pessoa concorde.
4. Leia em voz alta. Frase em que voce tropeca ou toma folego sobra.
5. Pergunte: "isso soa como voce?" e ajuste com o que ela responder.

## O que o script aponta e o que fazer
- **Enchimento** ("no mundo atual", "e importante ressaltar", "jornada", "mergulhar", "potencializar"): diga o fato. Em vez de "mergulhei na jornada de otimizar o painel", escreva "passei duas semanas tentando deixar o painel mais rapido".
- **"Nao e X, e Y"**: diga o que a coisa e. Em vez de "nao e so uma ferramenta, e uma mudanca de cultura", escreva o que mudou de fato no dia a dia.
- **Travessao em excesso**: use ponto ou virgula.
- **Emoji**: tire, a menos que a pessoa peca.
- **Markdown** (asteriscos, # de titulo): o LinkedIn nao mostra. Tire.
- **Hashtags demais e exclamacao demais**: de 3 a 5 hashtags e no maximo uma exclamacao.
- **Pergunta generica na abertura** ("Voce ja parou para pensar...?"): comece pelo fato ou pela historia.
- **Ritmo uniforme**: sinal fraco. Misture frase curta com uma mais longa; pode ser so o estilo da pessoa.

## O que torna o texto humano, alem de evitar vicios
- Detalhe especifico e verdadeiro (nome da ferramenta, tamanho do problema, o que deu errado).
- Primeira pessoa e uma opiniao clara, inclusive uma que nem todos aceitam.
- Admitir o que nao sabe ou o que ainda nao testou.
- Frases de tamanhos diferentes, palavras do dia a dia.
- Fechar com uma pergunta especifica ou um convite, nao com um resumo do que acabou de ser dito.

## Motivacao
Texto generico cansa quem le e some no feed, e o que parece escrito por IA custa a confianca de quem assina. Detalhe real e a unica coisa que nenhum texto generico tem, por isso a revisao troca frase vaga por fato e nunca por invencao.
