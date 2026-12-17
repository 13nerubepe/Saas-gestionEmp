import { APP_NAME } from '@/app/constants';
import { LegalAnswer } from './legal.service';

/**
 * US-20: what the founder hands to a lawyer when the agent is not reliable
 * enough. Plain text, so it can be pasted in an email or a WhatsApp message.
 * French only, like the rest of the interface until an i18n library is added.
 */
export function lawyerBrief(answer: LegalAnswer, today = new Date()): string {
    const lines = [
        'Demande d’avis juridique',
        `Préparée le ${today.toLocaleDateString('fr-FR')} avec l’assistant juridique de ${APP_NAME}.`,
        '',
        'Ma question :',
        answer.question,
        '',
        `Réponse de l’assistant (${new Date(answer.created_at).toLocaleDateString('fr-FR')}) :`,
        answer.answer
    ];
    if (answer.sources.length) {
        lines.push('', 'Textes cités :');
        for (const s of answer.sources) {
            lines.push(`- [${s.jurisdiction}] ${s.citation}${s.title ? ` — ${s.title}` : ''}${s.source_url ? ` (${s.source_url})` : ''}`);
        }
    } else {
        lines.push('', 'Aucun texte applicable n’a été trouvé par l’assistant.');
    }
    lines.push('', 'Pouvez-vous me dire ce qui s’applique à ma situation ?');
    return lines.join('\n');
}
