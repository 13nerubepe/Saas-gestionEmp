import { HttpErrorResponse } from '@angular/common/http';
import { ApiError } from './auth/auth.models';

// Messages per stable API error code (see `code` in API error bodies).
const MESSAGES_BY_CODE: Record<string, string> = {
    no_active_account: 'Email ou mot de passe incorrect.',
    authentication_failed: 'Email ou mot de passe incorrect.',
    not_authenticated: 'Votre session a expiré. Reconnectez-vous.',
    permission_denied: "Vous n'avez pas accès à cette action.",
    throttled: 'Trop de tentatives. Réessayez dans une minute.',
    llm_unavailable: "Le service d'IA est momentanément indisponible. Réessayez plus tard.",
    invoicing_not_available: "La facturation n'est pas encore disponible pour le pays de votre entreprise.",
    invoice_not_draft: 'Cette facture est émise : elle ne peut plus être modifiée.',
    invoice_empty: "Ajoutez au moins une ligne avant d'émettre la facture.",
    seller_details_missing: "Renseignez le NIU de votre entreprise (Mon profil) avant d'émettre une facture.",
    invalid_tax_rate: 'Taux de TVA inconnu.',
    invoice_not_payable: 'Seule une facture émise avec un reste à payer peut recevoir un paiement.',
    payment_exceeds_balance: 'Le paiement dépasse le reste à payer.',
    nothing_to_remind: 'Cette facture est déjà réglée : rien à relancer.',
    invoice_has_payments: "Annulez d'abord les paiements de cette facture.",
    invoice_not_cancellable: 'Seule une facture émise peut être annulée par un avoir.',
    already_reversed: 'Cette écriture est déjà annulée.',
    invalid_category: 'Cette catégorie ne correspond pas au sens du mouvement.',
    follow_up_closed: 'Ce suivi est déjà fait.',
    invalid_action_state: 'Cette action a déjà été traitée.',
    not_an_email_draft: 'Seuls une relance ou un message de suivi peuvent être envoyés par email.',
    import_file_too_large: 'Fichier trop volumineux : 1 Mo au maximum.',
    import_file_unreadable: "Ce fichier n'est pas un fichier CSV lisible. Dans Excel : Fichier › Enregistrer sous › CSV.",
    import_file_empty: 'Le fichier est vide.',
    import_name_column_missing: 'Le fichier doit contenir une colonne « Nom ».',
    import_too_many_rows: 'Trop de lignes : 1000 contacts au maximum par import.'
};

/** A message to show the user for any failed API call. */
export function apiErrorMessage(error: unknown, fallback = 'Une erreur est survenue. Réessayez.'): string {
    if (!(error instanceof HttpErrorResponse)) return fallback;
    if (error.status === 0) return 'Serveur injoignable. Vérifiez que le backend est démarré.';

    const body = (error.error ?? {}) as ApiError;
    if (body.code && MESSAGES_BY_CODE[body.code]) return MESSAGES_BY_CODE[body.code];
    if (typeof body.detail === 'string') return body.detail;

    // Validation errors: { field: ["message", ...] } — show the first one.
    for (const value of Object.values(body)) {
        if (Array.isArray(value) && typeof value[0] === 'string') return value[0];
    }
    return fallback;
}
