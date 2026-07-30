WITH cliente_titulo AS MATERIALIZED (
    SELECT DISTINCT ON (ct.nutitulo)
        ct.nutitulo,
        ct.cdcliente
    FROM public.ecrcclititulo AS ct
    ORDER BY
        ct.nutitulo,
        CASE WHEN UPPER(COALESCE(ct.flprincipal, '')) IN ('S', 'Y', '1', 'T') THEN 0 ELSE 1 END,
        COALESCE(ct.peparticipacao, 0) DESC,
        ct.cdcliente
),
unidade_titulo AS MATERIALIZED (
    SELECT DISTINCT ON (u.nutitulo)
        u.nutitulo,
        u.cdempreend,
        u.nuunidade
    FROM public.ecrcunidade AS u
    ORDER BY
        u.nutitulo,
        CASE WHEN UPPER(COALESCE(u.flprincipal, '')) IN ('S', 'Y', '1', 'T') THEN 0 ELSE 1 END,
        COALESCE(u.peparticipacao, 0) DESC,
        u.cdempreend,
        u.nuunidade
),
contrato_titulo AS MATERIALIZED (
    SELECT DISTINCT ON (c.nutitulo)
        c.nutitulo,
        c.nucontrato,
        c.nucontratoview,
        c.cdcontrato,
        c.dtcontrato,
        c.cdempresa,
        c.cdempreend
    FROM public.evndcontrato AS c
    WHERE c.nutitulo IS NOT NULL
    ORDER BY
        c.nutitulo,
        CASE WHEN UPPER(COALESCE(c.flsituacao, '')) IN ('A', 'S', '1', 'T') THEN 0 ELSE 1 END,
        c.dtcontrato DESC NULLS LAST,
        c.cdcontrato DESC NULLS LAST
),
unidade_contrato AS MATERIALIZED (
    SELECT DISTINCT ON (uc.cdempresa, uc.cdempreend, uc.nucontrato)
        uc.cdempresa,
        uc.cdempreend,
        uc.nucontrato,
        uc.nuunidade
    FROM public.evndunidadecontr AS uc
    ORDER BY
        uc.cdempresa,
        uc.cdempreend,
        uc.nucontrato,
        CASE WHEN UPPER(COALESCE(uc.flprincipal, '')) IN ('S', 'Y', '1', 'T') THEN 0 ELSE 1 END,
        COALESCE(uc.peparticipacao, 0) DESC,
        uc.nuunidade
),
telefone_principal AS MATERIALIZED (
    SELECT DISTINCT ON (f.cdcliente)
        f.cdcliente,
        f.nufone
    FROM public.ecadfonecliente AS f
    ORDER BY
        f.cdcliente,
        CASE WHEN UPPER(COALESCE(f.flprincipal, '')) IN ('S', 'Y', '1', 'T') THEN 0 ELSE 1 END,
        f.cdfonecliente
),
ultima_notificacao AS MATERIALIZED (
    SELECT DISTINCT ON (h.nutitulo, h.nuparcela)
        h.nutitulo,
        h.nuparcela,
        h.dtenvio,
        h.flenviouemail,
        h.flenviousms,
        h.demensagem
    FROM public.ecrchistnotcobranca AS h
    ORDER BY h.nutitulo, h.nuparcela, h.dtenvio DESC NULLS LAST
),
base AS MATERIALIZED (
    SELECT
        p.nutitulo,
        p.nuparcela,
        t.cdempresa,
        COALESCE(t.cdcliente, ct.cdcliente) AS cdcliente,
        p.dtvencto,
        p.cdtipocondicao,
        p.deobservacao AS observacao_parcela,
        t.deobservacao AS observacao_titulo,
        t.dtemissao,
        t.nudocumento,
        COALESCE(NULLIF(p.vlparcelaoriginal, 0), NULLIF(p.vloriginal, 0), 0) AS valor_original,
        GREATEST(
            COALESCE(
                p.vlsaldodevorig,
                COALESCE(NULLIF(p.vlparcelaoriginal, 0), NULLIF(p.vloriginal, 0), 0),
                0
            ),
            0
        ) AS saldo_principal,
        COALESCE(p.vlcorrecaoacumulada, 0) AS correcao_acumulada,
        COALESCE(p.vljuroemb, 0) AS juros_embutidos,
        COALESCE(p.vlseguro, 0)
            + COALESCE(p.vlsegurofixo, 0)
            + COALESCE(p.vlseguromip, 0)
            + COALESCE(p.vlsegurodfi, 0) AS seguros,
        COALESCE(p.vltaxaadm, 0) AS taxa_administrativa,
        COALESCE(ut.cdempreend, ctr.cdempreend) AS cdempreend,
        COALESCE(ut.nuunidade, uc.nuunidade) AS nuunidade,
        ctr.nucontrato,
        ctr.nucontratoview,
        ctr.cdcontrato,
        ctr.dtcontrato,
        n.dtenvio AS ultima_notificacao,
        n.flenviouemail,
        n.flenviousms,
        n.demensagem AS mensagem_notificacao
    FROM public.ecrcparcela AS p
    INNER JOIN public.ecrctitulo AS t
        ON t.nutitulo = p.nutitulo
    LEFT JOIN cliente_titulo AS ct
        ON ct.nutitulo = p.nutitulo
    LEFT JOIN unidade_titulo AS ut
        ON ut.nutitulo = p.nutitulo
    LEFT JOIN contrato_titulo AS ctr
        ON ctr.nutitulo = p.nutitulo
    LEFT JOIN unidade_contrato AS uc
        ON uc.cdempresa = ctr.cdempresa
       AND uc.cdempreend = ctr.cdempreend
       AND uc.nucontrato = ctr.nucontrato
    LEFT JOIN ultima_notificacao AS n
        ON n.nutitulo = p.nutitulo
       AND n.nuparcela = p.nuparcela
    WHERE p.dtvencto IS NOT NULL
)
SELECT
    (b.nutitulo::text || '-' || b.nuparcela::text) AS source_id,
    b.cdcliente::text AS client_id,
    cli.nmcliente::text AS client,
    COALESCE(NULLIF(cf.nucpf, ''), NULLIF(cj.nucnpj, ''))::text AS cpf_cnpj,
    COALESCE(NULLIF(cli.nufonecel, ''), NULLIF(tp.nufone, ''))::text AS phone,
    NULLIF(cli.deemail, '')::text AS email,
    CASE
        WHEN emp.cdobra IS NOT NULL AND NULLIF(emp.nmempreend, '') IS NOT NULL
            THEN 'Obra ' || emp.cdobra::text || ' - ' || emp.nmempreend
        WHEN NULLIF(emp.nmempreend, '') IS NOT NULL
            THEN emp.nmempreend
        WHEN b.cdempreend IS NOT NULL
            THEN 'Empreendimento ' || b.cdempreend::text
        ELSE NULL
    END::text AS work,
    COALESCE(
        NULLIF(emp.nmempreend, ''),
        CASE WHEN b.cdempreend IS NOT NULL THEN 'Empreendimento ' || b.cdempreend::text END
    )::text AS enterprise,
    COALESCE(
        NULLIF(unid.nmmodulo, ''),
        NULLIF(unid.nmlocal, ''),
        CASE WHEN NULLIF(unid.nupavimento, '') IS NOT NULL THEN 'Pavimento ' || unid.nupavimento END
    )::text AS block,
    COALESCE(b.nuunidade::text, unid.nuunidade::text)::text AS unit,
    COALESCE(
        NULLIF(b.nucontratoview::text, ''),
        NULLIF(b.nucontrato::text, ''),
        NULLIF(b.cdcontrato::text, ''),
        NULLIF(b.nudocumento::text, ''),
        'Título ' || b.nutitulo::text
    )::text AS contract,
    b.dtcontrato::date AS sale_date,
    b.nuparcela::text AS installment,
    COALESCE(NULLIF(tc.detipocondicao, ''), 'Não informado')::text AS installment_type,
    b.dtemissao::date AS issue_date,
    b.dtvencto::date AS due_date,
    ROUND(b.valor_original::numeric, 2) AS original_value,
    ROUND(b.juros_embutidos::numeric, 2) AS interest,
    0::numeric AS fine,
    ROUND(b.correcao_acumulada::numeric, 2) AS correction,
    ROUND((
        b.saldo_principal
        + b.correcao_acumulada
        + b.juros_embutidos
        + b.seguros
        + b.taxa_administrativa
    )::numeric, 2) AS updated_value,
    ROUND(GREATEST(b.valor_original - b.saldo_principal, 0)::numeric, 2) AS received_value,
    ROUND(b.saldo_principal::numeric, 2) AS balance,
    CASE
        WHEN b.saldo_principal <= 0 THEN 'Paga'
        WHEN b.dtvencto < CURRENT_DATE THEN 'Vencida'
        ELSE 'A vencer'
    END::text AS financial_status,
    CASE
        WHEN b.ultima_notificacao IS NULL THEN NULL
        WHEN UPPER(COALESCE(b.flenviouemail, '')) IN ('S', 'Y', '1', 'T')
         AND UPPER(COALESCE(b.flenviousms, '')) IN ('S', 'Y', '1', 'T')
            THEN 'E-mail e SMS enviados'
        WHEN UPPER(COALESCE(b.flenviouemail, '')) IN ('S', 'Y', '1', 'T')
            THEN 'E-mail enviado'
        WHEN UPPER(COALESCE(b.flenviousms, '')) IN ('S', 'Y', '1', 'T')
            THEN 'SMS enviado'
        ELSE 'Notificação registrada'
    END::text AS collection_status,
    NULL::text AS owner,
    b.ultima_notificacao::date AS last_action,
    NULL::date AS next_action,
    NULLIF(
        CONCAT_WS(
            ' | ',
            NULLIF(b.observacao_titulo, ''),
            NULLIF(b.observacao_parcela, ''),
            NULLIF(b.mensagem_notificacao, '')
        ),
        ''
    )::text AS notes
FROM base AS b
LEFT JOIN public.ecadcliente AS cli
    ON cli.cdcliente = b.cdcliente
LEFT JOIN public.ecadclifis AS cf
    ON cf.cdcliente = b.cdcliente
LEFT JOIN public.ecadclijur AS cj
    ON cj.cdcliente = b.cdcliente
LEFT JOIN telefone_principal AS tp
    ON tp.cdcliente = b.cdcliente
LEFT JOIN public.evndtipocondicao AS tc
    ON tc.cdtipocondicao = b.cdtipocondicao
LEFT JOIN public.evndunidade AS unid
    ON unid.cdempreend = b.cdempreend
   AND unid.nuunidade = b.nuunidade
LEFT JOIN public.ecadempreend AS emp
    ON emp.cdempreend = b.cdempreend
