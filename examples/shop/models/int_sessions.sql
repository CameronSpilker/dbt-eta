-- depends_on: {{ ref('stg_sessions') }}
-- depends_on: {{ ref('stg_events') }}
select range as id, {{ busy(40000) }} from range(250000)
