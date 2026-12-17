import { lawyerBrief } from './lawyer-brief';
import { LegalAnswer } from './legal.service';

describe('lawyerBrief', () => {
    const answer: LegalAnswer = {
        id: 'a1',
        conversation_id: 'c1',
        question: 'Puis-je prolonger une période d’essai ?',
        answer: 'Une seule fois, selon l’article 28.',
        found_sources: true,
        confidence: 'low',
        referral: true,
        referral_text: 'Demandez l’avis d’un avocat.',
        sources: [{ rank: 1, jurisdiction: 'CM', citation: 'Code du travail, art. 28', title: 'Période d’essai', content: '…', source_url: '', effective_date: null }],
        disclaimer: '',
        created_at: '2026-12-01T10:00:00Z'
    };

    it('gives the lawyer the question, the answer and the articles', () => {
        const text = lawyerBrief(answer, new Date('2026-12-17T08:00:00Z'));
        expect(text).toContain('Puis-je prolonger une période d’essai ?');
        expect(text).toContain('Une seule fois, selon l’article 28.');
        expect(text).toContain('- [CM] Code du travail, art. 28 — Période d’essai');
        expect(text).toContain('17/12/2026');
    });

    it('says so when no text was found', () => {
        const text = lawyerBrief({ ...answer, sources: [], found_sources: false });
        expect(text).toContain('Aucun texte applicable');
        expect(text).not.toContain('Textes cités');
    });
});
