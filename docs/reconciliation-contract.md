# RC-05 — Contrato de reconciliação (CHAT 02 / GER-051-A)

Base preservada: 72b410fbea9533902a0abc81696acba1503944dd. Escopo HOM-INS-003 e COMP-R01. Contrato proposto para implementação pelo CHAT 01 e aceitação independente pelo CHAT 03; este commit não fecha ocorrências.

## Invariantes obrigatórios

- Identificador opaco, imutável e não reutilizável de conta, independente do apelido e do id inteiro SQLite. Migração determinística ou mapa persistente para backups legados; identidade ambígua implica bloqueio da restauração, nunca associação por apelido.
- Registro durável de exclusão lógica/definitiva e invalidação de credenciais, fora do volume restaurável do aplicativo. Minimizar dados: identificador opaco, tipo, sequência monotônica, versão e instante; não registrar nome, senha, hash de senha ou conteúdo de palpite no ledger. Proteger permissões, integridade e disponibilidade; manter cópia independente e verificar continuidade da sequência.
- Exclusão e mudanças de credenciais: protocolo de intenção durável antes de modificar o banco e confirmação após commit. Intenção não resolvida impede reabertura; recuperação idempotente e conservadora. Não declarar atomicidade entre dois bancos sem protocolo comprovado.
- Restauração somente em manutenção, com novas escritas bloqueadas, operações em curso drenadas, backup recente verificado, acesso exclusivo e banco candidato separado. Nunca restaurar automaticamente snapshot antigo em produção.
- Reconciliar eventos até watermark validado antes de promover o candidato. Exclusão definitiva domina eventos anteriores; exclusão lógica não pode reativar conta indevidamente; reativação legítima exige evento explícito. Credenciais antigas não podem voltar a funcionar: se o estado mais recente não puder ser comprovado, exigir redefinição segura. Revogar todas as sessões restauradas, incluindo administrativas.
- Preservar registros não afetados, estado oficial, Radar e auditoria necessária; tratamento de palpites históricos de contas excluídas deve seguir política institucional aprovada, sem reintroduzir identificadores pessoais. Não inventar política de retenção.
- Falha de integridade, ledger indisponível, versão desconhecida, lacuna de sequência, identidade ambígua ou erro de reconciliação: manter manutenção, preservar evidências e candidato; não promover. Rollback para binário legado que não entende o contrato não pode reabrir escrita sem proteção equivalente.
- Rotação ordinária de backups em até 30 dias, sujeita à política institucional; retenção excepcional documentada. Ledger/tombstones devem sobreviver a todos os backups restauráveis relevantes; não apagar prematuramente. CONT-22 exige inventário e destinação autorizada de cópias com dados reais.

## Interface operacional mínima

Implementação deve fornecer verificação de ledger e watermark, reconciliação offline sobre cópia candidata, resultado sem segredos com contagens e integridade, código de saída não zero em falha e bloqueio de promoção até validação. Caminhos e formato concretos serão definidos no código do CHAT 01; não assumir que já existem.

## Testes de aceitação específicos

REC-01: snapshot anterior à exclusão lógica não reativa conta. REC-02: exclusão definitiva não ressuscita conta. REC-03: todas as sessões restauradas revogadas, inclusive admin. REC-04: senha antiga rejeitada. REC-05: reutilização de apelido/id inteiro não afeta outra identidade. REC-06: dados alheios, Radar e resultados preservados. REC-07: repetição idempotente. REC-08: interrupção antes/depois do commit e da confirmação mantém bloqueio seguro. REC-09: ledger ausente, corrompido ou com lacuna impede promoção. REC-10: snapshot legado ambíguo impede promoção. REC-11: concorrência e drenagem sem perda de escrita recente. REC-12: rollback legado não elimina Radar nem reintroduz dados. REC-13: retenção e rotação verificáveis, sem descarte prematuro de tombstones. REC-14: logs e relatórios sem segredos nem dados pessoais desnecessários. Executar com dados sintéticos e validar APIs, não apenas SQL.

## Limites

Nenhum merge na main, deploy produtivo ou alteração na RC-04. O contrato é uma entrega técnica para coordenação; a implementação e os testes ainda precisam ocorrer. Evidências anteriores PD-05, PD-07-04-D/E e INF-009 são preservadas, sem reclassificar protótipo como solução final.
