import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { ActionsService, ProposedAction } from '@/app/core/agents/actions.service';
import { AdvisorService } from '@/app/core/advisor/advisor.service';
import { apiErrorMessage } from '@/app/core/api-errors';
import { AppConstantRoute } from '@/app/constants';

/**
 * US-07: send an AI draft by email from the application, in two decisions.
 * 1. "Préparer l'envoi" turns the draft into a pending action (nothing sent).
 * 2. "Valider et envoyer" approves it with the text as edited above, or
 *    "Rejeter" drops it. A failed send stays approved and can be retried.
 * Each step is written to the audit log by the API.
 */
@Component({
    selector: 'app-email-action-panel',
    standalone: true,
    imports: [FormsModule, RouterLink, ButtonModule, InputTextModule],
    template: `
        <div class="flex flex-col gap-3 rounded-lg border border-surface-200 p-3 dark:border-surface-700">
            @if (action(); as a) {
                @switch (a.status) {
                    @case ('pending') {
                        <p class="!m-0 flex items-start gap-2 text-sm"><i class="pi pi-hourglass mt-0.5 text-amber-600" aria-hidden="true"></i>Email prêt pour {{ a.payload.to }}, en attente de votre validation. Rien n'est parti.</p>
                        <div class="flex flex-wrap gap-2">
                            <p-button label="Valider et envoyer" icon="pi pi-send" size="small" [loading]="busy()" (onClick)="approve(a)" />
                            <p-button label="Rejeter" icon="pi pi-times" size="small" severity="secondary" [outlined]="true" [disabled]="busy()" (onClick)="reject(a)" />
                        </div>
                    }
                    @case ('executed') {
                        <p class="!m-0 flex items-start gap-2 text-sm text-green-700 dark:text-green-400" role="status">
                            <i class="pi pi-check-circle mt-0.5" aria-hidden="true"></i>Email envoyé à {{ a.payload.to }} et ajouté à l'historique du client.
                        </p>
                    }
                    @case ('rejected') {
                        <p class="!m-0 flex items-start gap-2 text-sm text-muted-color" role="status"><i class="pi pi-ban mt-0.5" aria-hidden="true"></i>Envoi rejeté : rien n'est parti.</p>
                    }
                    @case ('approved') {
                        <p class="!m-0 flex items-start gap-2 text-sm text-red-600" role="alert"><i class="pi pi-exclamation-triangle mt-0.5" aria-hidden="true"></i>L'envoi a échoué : {{ a.last_error }}</p>
                        <div><p-button label="Réessayer" icon="pi pi-refresh" size="small" [outlined]="true" [loading]="busy()" (onClick)="retry(a)" /></div>
                    }
                }
                <a [routerLink]="['/', actionsPath]" class="text-xs font-medium text-primary">Toutes les actions à valider</a>
            } @else {
                <div class="flex flex-col gap-2">
                    <label for="email-action-to" class="text-sm font-medium">Envoyer depuis l'application à</label>
                    <input pInputText id="email-action-to" type="email" [ngModel]="to()" (ngModelChange)="to.set($event)" placeholder="client@exemple.cm" />
                </div>
                <div>
                    <p-button label="Préparer l'envoi" icon="pi pi-envelope" size="small" [outlined]="true" [loading]="busy()" [disabled]="!validTo() || !subject().trim() || !body().trim()" (onClick)="propose()" />
                </div>
                <p class="!m-0 text-xs text-muted-color">L'email ne part qu'après votre validation. Le client peut vous répondre directement.</p>
            }
            @if (error()) {
                <p class="!m-0 text-sm text-red-600" role="alert">{{ error() }}</p>
            }
        </div>
    `
})
export class EmailActionPanel {
    private readonly advisor = inject(AdvisorService);
    private readonly actions = inject(ActionsService);

    /** The advisor draft (reminder or follow-up message) to send. */
    readonly exchangeId = input.required<string>();
    readonly defaultTo = input('');
    /** The text as the founder edited it in the parent dialog. */
    readonly subject = input.required<string>();
    readonly body = input.required<string>();

    readonly to = signal('');
    readonly action = signal<ProposedAction | null>(null);
    readonly busy = signal(false);
    readonly error = signal('');
    readonly actionsPath = AppConstantRoute.Actions_PATH;

    constructor() {
        // A new draft: start over (the earlier action stays in "Actions à valider").
        effect(() => {
            this.exchangeId();
            const to = this.defaultTo();
            untracked(() => {
                this.to.set(to);
                this.action.set(null);
                this.error.set('');
            });
        });
    }

    validTo(): boolean {
        return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(this.to().trim());
    }

    propose(): void {
        this.run(this.advisor.proposeEmail(this.exchangeId(), { to: this.to().trim(), subject: this.subject(), body: this.body() }));
    }

    approve(a: ProposedAction): void {
        this.run(this.actions.approve(a.id, { subject: this.subject(), body: this.body() }));
    }

    reject(a: ProposedAction): void {
        this.run(this.actions.reject(a.id));
    }

    retry(a: ProposedAction): void {
        this.run(this.actions.retry(a.id));
    }

    private run(request: ReturnType<ActionsService['retry']>): void {
        if (this.busy()) return;
        this.busy.set(true);
        this.error.set('');
        request.subscribe({
            next: (action) => {
                this.action.set(action);
                this.busy.set(false);
            },
            error: (error) => {
                this.error.set(apiErrorMessage(error));
                this.busy.set(false);
            }
        });
    }
}
