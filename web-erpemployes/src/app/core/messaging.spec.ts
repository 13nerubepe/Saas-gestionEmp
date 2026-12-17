import { mailtoUrl, whatsappUrl } from './messaging';

describe('messaging links', () => {
    it('targets an international number on WhatsApp', () => {
        expect(whatsappUrl('+237 6 99 00 11 22', 'Bonjour')).toBe('https://wa.me/237699001122?text=Bonjour');
        expect(whatsappUrl('00237699001122', 'a b')).toBe('https://wa.me/237699001122?text=a%20b');
    });

    it('lets WhatsApp ask for the contact when the number is local or missing', () => {
        expect(whatsappUrl('699001122', 'x')).toBe('https://wa.me/?text=x');
        expect(whatsappUrl('', 'x')).toBe('https://wa.me/?text=x');
    });

    it('encodes the email subject and body', () => {
        expect(mailtoUrl('a@b.cm', 'Suivi & devis', 'Ligne 1\nLigne 2')).toBe('mailto:a@b.cm?subject=Suivi%20%26%20devis&body=Ligne%201%0ALigne%202');
    });
});
