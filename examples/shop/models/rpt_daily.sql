-- depends_on: {{ ref('fct_orders') }}
-- depends_on: {{ ref('fct_sessions') }}
select range as id, {{ busy(5000) }} from range(365)
