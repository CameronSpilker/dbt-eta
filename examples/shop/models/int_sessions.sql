-- depends_on: {{ ref('stg_sessions') }}
-- depends_on: {{ ref('stg_events') }}
select 1 as id, {{ busy(40000) }}
