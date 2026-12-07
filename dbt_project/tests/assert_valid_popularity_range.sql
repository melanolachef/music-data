-- Regra de negócio: popularidade do Spotify deve estar sempre no intervalo [0, 100]
select
    'dim_musicas' as model_name,
    musica_sk as entity_sk,
    popularity
from {{ ref('dim_musicas') }}
where popularity is not null
  and (popularity < 0 or popularity > 100)

union all

select
    'dim_artistas' as model_name,
    artista_sk as entity_sk,
    popularity
from {{ ref('dim_artistas') }}
where popularity is not null
  and (popularity < 0 or popularity > 100)
