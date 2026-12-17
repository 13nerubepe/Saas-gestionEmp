import { Component, computed, input, signal } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { TagModule } from 'primeng/tag';
import { LegalAnswer, LegalConfidence } from '@/app/core/agents/legal.service';
import { lawyerBrief } from '@/app/core/agents/lawyer-brief';

const CONFIDENCE: Record<Exclude<LegalConfidence, ''>, { label: string; severity: 'success' | 'warn' | 'danger' }> = {
    high: { label: 'Fiabilité élevée', severity: 'success' },
    medium: { label: 'Fiabilité moyenne', severity: 'warn' },
    low: { label: 'Fiabilité faible', severity: 'danger' }
};

/**
 * One agent answer: reliability (US-16), text, cited sources (expandable),
 * referral to a lawyer with a file to hand over (US-20), disclaimer.
 */
@Component({
    selector: 'app-legal-answer-view',
    standalone: true,
    imports: [ButtonModule, TagModule],
    template: `
        <div class="flex flex-col gap-4">
            @if (confidence(); as c) {
                <div class="flex flex-wrap items-center gap-2">
                    <p-tag [value]="c.label" [severity]="c.severity" [rounded]="true" />
                </div>
            }

            <div class="rounded-xl border border-surface-200 bg-surface-50 p-4 text-sm leading-6 dark:border-surface-700 dark:bg-surface-800" style="white-space: pre-line">{{ answer().answer }}</div>

            @if (answer().referral) {
                <div class="flex flex-col gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200" role="note">
                    <p class="!m-0 flex items-start gap-2">
                        <i class="pi pi-user mt-0.5" aria-hidden="true"></i><span>{{ answer().referral_text }}</span>
                    </p>
                    <div class="flex flex-wrap items-center gap-2">
                        <p-button [label]="copied() ? 'Dossier copié' : 'Copier le dossier pour mon avocat'" [icon]="copied() ? 'pi pi-check' : 'pi pi-copy'" severity="warn" size="small" [outlined]="true" (onClick)="copyBrief()" />
                        @if (copyError()) {
                            <span class="text-xs" role="alert">Copie impossible : sélectionnez la réponse et copiez-la vous-même.</span>
                        }
                    </div>
                </div>
            }

            @if (answer().sources.length) {
                <div class="flex flex-col gap-2">
                    <span class="text-xs font-semibold uppercase text-surface-500">Sources</span>
                    @for (s of answer().sources; track s.rank) {
                        <details class="rounded-lg border border-surface-200 p-3 text-sm dark:border-surface-700">
                            <summary class="cursor-pointer font-medium">
                                <p-tag [value]="s.jurisdiction" severity="secondary" class="mr-2" />
                                {{ s.citation }}
                            </summary>
                            <p class="mb-0 mt-2 text-surface-600 dark:text-surface-300">{{ s.content }}</p>
                            @if (s.source_url) {
                                <a [href]="s.source_url" target="_blank" rel="noopener" class="mt-2 inline-block text-xs text-primary">Texte officiel</a>
                            }
                        </details>
                    }
                </div>
            }

            <p class="m-0 flex items-start gap-2 text-xs text-surface-500">
                <i class="pi pi-info-circle mt-0.5"></i>
                <span>{{ answer().disclaimer }}</span>
            </p>
        </div>
    `
})
export class LegalAnswerView {
    readonly answer = input.required<LegalAnswer>();
    /** Answers given before US-16 have no measured reliability: no badge. */
    readonly confidence = computed(() => {
        const c = this.answer().confidence;
        return c ? CONFIDENCE[c] : null;
    });
    readonly copied = signal(false);
    readonly copyError = signal(false);

    copyBrief(): void {
        this.copyError.set(false);
        if (!navigator.clipboard) {
            this.copyError.set(true); // Plain HTTP or an old browser: no clipboard API.
            return;
        }
        navigator.clipboard.writeText(lawyerBrief(this.answer())).then(
            () => {
                this.copied.set(true);
                setTimeout(() => this.copied.set(false), 2500);
            },
            () => this.copyError.set(true)
        );
    }
}
