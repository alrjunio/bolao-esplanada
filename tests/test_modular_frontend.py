"""GER-052-A: modular assets and FastAPI route use the original approved shell."""
import unittest
from fastapi.testclient import TestClient
from app.main import app

class FrontendIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client=TestClient(app)
    @classmethod
    def tearDownClass(cls):
        cls.client.close()
    def test_modular_route_renders_approved_shell(self):
        response=self.client.get('/v3')
        self.assertEqual(response.status_code,200)
        self.assertIn('Bolão da Esplanada',response.text)
        self.assertIn('/v3-assets/css/variables.css',response.text)
        self.assertIn('/v3-assets/js/v3-integration.js',response.text)
        self.assertIn('id="palpites"',response.text)
        self.assertIn('id="radar"',response.text)
        self.assertIn('id="admin"',response.text)
    def test_original_styles_and_functional_adapter(self):
        for path,needle in [('/v3-assets/css/variables.css','--red'),
                            ('/v3-assets/js/app.js','const nav='),
                            ('/v3-assets/js/v3-integration.js','/api/own')]:
            response=self.client.get(path)
            self.assertEqual(response.status_code,200,path)
            self.assertIn(needle,response.text)
    def test_live_shell_has_real_adapter_not_prototype_simulators(self):
        r=self.client.get('/v3')
        self.assertEqual(r.status_code,200)
        html=r.text
        self.assertIn('/v3-assets/js/v3-integration.js',html)
        for script in ('predictions.js','radar.js','admin.js','comparison.js','simulator.js'):
            self.assertNotIn('/v3-assets/js/'+script,html)

    def test_official_save_handler_not_blocked_by_optional_admin_queries(self):
        js=self.client.get('/v3-assets/js/v3-integration.js')
        self.assertEqual(js.status_code,200,js.text)
        code=js.text
        # Optional lookups (custom ministries, name review, ministry-name
        # review and proposals) must never be awaited before the official
        # results handler is attached.
        self.assertNotIn('await Promise.all([loadCustom(),loadReview()])',code)
        lookups='void Promise.allSettled([loadCustom(),loadReview(),loadMinistryReview(),loadMinistryProposals()])'
        self.assertIn(lookups,code)
        lookup_position=code.index(lookups)
        handler_position=code.index("by('officialAdd').onclick=async()=>")
        self.assertLess(lookup_position,handler_position)
        self.assertNotIn('await Promise.allSettled(',code[:handler_position])
        self.assertIn("by('officialAdd').onclick=async()=>",code)
        self.assertIn("await send('/api/state'",code)
        self.assertIn("Salvando registro oficial",code)
        self.assertIn("Não foi possível salvar o resultado oficial:",code)
        self.assertIn("Outro administrador ou módulo atualizou a apuração",code)
        self.assertIn("Os campos foram preservados; revise e tente novamente.",code)

    def test_ministry_equivalence_review_separates_pending_from_history(self):
        js=self.client.get('/v3-assets/js/v3-integration.js')
        self.assertEqual(js.status_code,200,js.text)
        code=js.text
        self.assertIn("api('/api/ministry-review-history')",code)
        self.assertIn("records.filter(r=>(r.status||'pending')==='pending')",code)
        self.assertIn("records.filter(r=>(r.status||'pending')!=='pending')",code)
        self.assertIn("data-ministry-review-toggle",code)
        self.assertIn("data-ministry-review-actions",code)
        self.assertIn("await loadMinistryReview()",code)
        self.assertIn("Histórico de decisões",code)
        self.assertIn("Pendentes de conferência",code)


    def test_inf040_equivalence_actions_follow_current_state(self):
        code=self.client.get('/v3-assets/js/v3-integration.js').text
        self.assertIn("item.status==='approved'?'<button",code)
        self.assertIn("Revogar aprovação",code)
        self.assertIn("Reavaliar e aprovar",code)
        self.assertNotIn("Rejeitar / revogar</button>",code)
        self.assertIn("if(!button||ministryDecisionBusy)return",code)
        self.assertGreaterEqual(code.count("await refreshMinistrySections()"),2)
        self.assertIn("await Promise.all([loadMinistryProposals(),loadCustom(),refreshLockCenter()])",code)

    def test_inf040_similarity_filter_is_display_only_and_keeps_explicit_proposals(self):
        code=self.client.get('/v3-assets/js/v3-integration.js').text
        self.assertIn("let ministrySimilarityMinimum=60",code)
        # INF-047-A: explicit proposals have one independent card, not an
        # exception to the threshold for each candidate pair.
        self.assertIn("!r.explicitProposal&&r.similarity>=ministrySimilarityMinimum",code)
        self.assertIn("filter(x=>x.similarity>=ministrySimilarityMinimum)",code)
        self.assertIn("data-ministry-proposal-card",code)
        self.assertIn("data-proposal-automatic",code)
        self.assertIn("filter(x=>norm(x.official).includes(norm(term)))",code)
        self.assertNotIn("r.explicitProposal||r.similarity>=ministrySimilarityMinimum",code)
        self.assertIn(".sort((a,b)=>b.similarity-a.similarity)",code)
        self.assertIn("ministrySuggestionCount",code)
        self.assertIn("value<0||value>100",code)
        self.assertIn("records.filter(r=>(r.status||'pending')!=='pending')",code)

    def test_legacy_homepage_untouched(self):
        r=self.client.get('/')
        self.assertEqual(r.status_code,200)
        self.assertIn('EDIÇÃO 2027',r.text)
