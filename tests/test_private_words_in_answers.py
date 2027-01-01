"""What the user marked private in a chat does not come back through what the assistant says last."""
import json
import time
import unittest
from unittest import mock

from test_ws import Base
from ws import core, private_words, resume, transcripts

SECRET = 'We must keep the launch day 14 March secret.'
STEP = 'Last assistant summary / next step: '


class PrivateWordsInAnswersTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'fixture')

    def chat(self, *turns):
        """A chat log of these (who, text) turns; the assistant works in each of its turns."""
        rows = [{'type': 'user', 'message': {'content': text}} if who == 'user' else
                {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': text}]}} for who, text in turns]
        path = self.root / 'chat.jsonl'; path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
        return path

    def saved(self, said, answer):
        """What is saved as the assistant's last word after these messages of the user."""
        said = [said] if isinstance(said, str) else said
        core.capture_decisions(self.root, str(self.chat(*(('user', text) for text in ('Always use tabs in this project.', *said)), ('assistant', answer))), 'claude')
        block = core.task_read(self.root, 'T-1', ['Handoff'])['sections'].get('Handoff', '')
        self.assertIn('Always use tabs', block)  # what the user said openly stays
        return block.split(STEP.rstrip(), 1)[1].split('<!--')[0].strip()

    def test_an_answer_that_says_private_words_again_is_saved_without_them(self):
        for said, answer, secret in (
                (f'Plan the launch page. {SECRET} #private', 'Next step: build the page and keep the launch day 14 March secret.', '14 March'),
                ('<private>The launch day is 14 March</private> plan the page.', 'Next step: build the page; the launch day is 14 March.', '14 March'),
                (f'/private {SECRET}', 'I wrote the page and will release it on 14 March.', '14 March'),  # no step: the answer itself is what is saved
                (f'{SECRET} #private', 'Next step: build the page for LAUNCH   DAY "14  march".', '14 march'),
                (f'{SECRET} #private', 'Done.\n- launch day:\n- **14** _March_', 'March'),
                (f'{SECRET} #private', 'Next step: release it on the 14th.', '14th'),
                ('The budget is 45,000 euros. #private', 'Next step: write the offer for 45000.', '45000'),
                ('Our new client is Nightingale. #private', 'Next step: write the page for Nightingale.', 'Nightingale'),
                ('Nightingale signed today. #private', "Nightingale's page is ready.", 'Nightingale'),
                ('Nightingale wants to sell. #private', 'Next step: rename nightingale.css.', 'nightingale'),
                ('our new client is nightingale #private', 'Next step: write the page for Nightingale.', 'Nightingale'),
                ('The code word is bluebird. #private', 'Next step: use bluebird in the form.', 'bluebird'),
                ('The invoices go through the old warehouse. #private', 'Next step: move the invoice table out of the warehouse.', 'warehouse'),
                ('we are broke #private', 'Next step: say that we are broke.', 'broke'),
                ('Die Preise steigen im Herbst. #private', 'Next step: Preise im Herbst anpassen.', 'Herbst'),
                ('Найтингейл наш новый клиент #private', 'Next step: страница для Найтингейла.', 'Найтингейл'),
                ('发布日期是三月十四日，不要告诉别人。 #private', 'Next step: 在三月十四日发布页面', '三月十四日'),
                ('लॉन्च 14 मार्च को है #private', 'Next step: 14 मार्च को पेज दिखाओ', 'मार्च')):
            with self.subTest(said=said, answer=answer): self.assertNotIn(secret, self.saved(said, answer))

    def test_small_numbers_short_names_and_one_word_secrets(self):
        for said, step in (('The launch is on 3 May.', 'get it ready by 3 May'), ('Launch: May 3', 'get it ready by 3 May'), ('the launch is on 3 may', 'get it ready by May 3rd'), ('We give them a discount of 8%.', 'add the 8% discount to the invoice'),
                           ('It costs 7 €', 'write 7 euros into the offer'), ('$9 per seat', 'show $9 on the page'), ('salaries go up by 4 percent', 'add 4% to the table'), ('We meet at 9 am.', 'be ready at 9am'), ('We have 3 customers.', 'write to the 3 customers'),
                           ('PIN 7', 'enter PIN 7'), ('call 0171 5550199', 'call 01715550199'), ('call +491715550199', 'call +49 171 555 0199'), ('Our client is Green Leaf.', 'open greenleaf.example'), ('Our client is GreenLeaf.', 'write to Green Leaf'),
                           ('we pay them 45k', 'write 45 k into the offer'), ('I have cancer', 'plan the work around the cancer'), ('I am pregnant', 'plan the work, you are pregnant'), ('I have an interview tomorrow', 'prepare the interview'),
                           ('my salary is too low', 'talk about the salary'), ('nightingale signed the contract', 'write to nightingale'), ('the partner is hp', 'write to hp'), ('We move to R&D.', 'write to R&D')):
            with self.subTest(said=said, step=step): self.assertIn('(private)', self.saved(f'{said} #private', f'Next step: add the footer, then {step}.'))

    def test_a_password_or_a_code_name_may_be_an_ordinary_word(self):
        for said, secret in (('the password is calendar', 'calendar'), ('The code name is Cloud.', 'Cloud'), ('the new name is Window', 'Window'), ('The project is called Notes.', 'Notes'), ('pw: summary', 'summary'),
                             ('pw tulipgarden', 'tulipgarden'), ('pass tulipgarden', 'tulipgarden'), ('wifi pw tulipgarden', 'tulipgarden'), ('use tulipgarden as password', 'tulipgarden'), ('codename bluefin', 'bluefin'),
                             ('project bluefin', 'bluefin'), ('its called bluefin', 'bluefin'), ('we call it bluefin', 'bluefin'), ('login admin tulipgarden', 'tulipgarden'), ('The branch name should be bluefin.', 'bluefin')):
            with self.subTest(said=said): self.assertNotIn(secret, self.saved(f'{said} #private', f'Next step: open the footer and try {secret} there.'))
        for said, step in (('the password is wrong on the form', 'repair the wrong total'), ('the file name is missing', 'add the missing test'), ('hide the password field', 'add a field for the address'), ('all tests pass locally now', 'run the page locally'),
                           ('the name is too long for the table', 'make the table wider'), ('He uses the same password everywhere.', 'use the new helper everywhere'), ('I need a password reset.', 'add a reset button to the form'),
                           ('My colleague changed the password recently.', 'sort the list by recently changed rows'), ('My boss called back.', 'go back to the old layout'), ('Token expired', 'hide expired entries'), ('Call him after lunch.', 'sort the list after the import')):
            with self.subTest(said=said): self.assertEqual(self.saved(f'{said} #private', f'Next step: {step}.'), f'Next step: {step}.')

    def test_a_long_row_of_signs_behind_a_name_takes_no_time(self):
        start = time.process_time(); marked = private_words.Private(); marked.add('password is x' + '-' * 50000 + 'x y z'); marked.add('pw x' + '=' * 50000 + ' y')
        self.assertLess(time.process_time() - start, 12)

    def test_the_step_behind_a_colon_stays(self):
        said = 'Between us: we launch on 24 March and the first customer is Bison Bakery. #private'
        for answer, kept in (('Left before the 24 March launch for Bison Bakery: add `tests/test_totals.py`.', 'Left before (private) for (private): add `tests/test_totals.py`.'),
                             ('Next step: for Bison Bakery: add the footer.', 'Next step: (private): add the footer.'), ('Next step: tell them: the launch is on 24 March.', 'Next step: tell them: the launch is on (private).')):
            with self.subTest(answer=answer): self.assertEqual(self.saved(said, answer), kept)

    def test_a_short_sentence_said_again_nearly_word_for_word(self):
        for said, step in (('I look for a new job.', 'write the text, as you look for a new job'), ('I drink too much.', 'plan a walk, since you drink too much'), ('We talk with two buyers.', 'send the numbers to the two buyers'), ('We talk with two buyers.', 'send the numbers to the 2 buyers'),
                           ('I take antidepressants.', 'look what goes with your antidepressants'), ('i met priya at the fair', 'write to priya'), ('We hire 20 people in porto', 'open the page about porto'), ('The door code is 47 11.', 'enter 4711'), ('Le client est José.', 'write to Jose'),
                           ('anna gets a promotion', 'write about the promotion'), ('Launch: 14.03.2027', 'be ready by 14 March 2027'), ('The launch day is 14 March.', 'be ready on 2027-03-14'), ('The launch day is 14 March.', 'be ready on 14.3. at noon'), ('The launch is on 3 May.', 'be ready by 3.5. at noon'), ('The price is 4.11 euros.', 'write to the partner about 4.11')):
            with self.subTest(said=said, step=step): self.assertIn('(private)', self.saved(f'{said} #private', f'Next step: add the footer, then {step}.'))
        self.assertEqual(self.saved('The price is <private>9</private> euros. Go on.', 'Next step: write 9 euros for the table.'), 'Next step: (private) for the table.')

    def test_marks_in_what_a_person_types_in_other_places_than_the_prompt(self):
        """Behind a slash command, behind `!`, and in the answer to a question or to a refused tool."""
        command = '<command-message>plan</command-message>\n<command-name>/plan</command-name>\n<command-args>{}</command-args>'; result = lambda text: [{'type': 'tool_result', 'tool_use_id': 't', 'content': text}]
        for typed in (command.format(f'{SECRET} Plan the page. #private'), f'<command-name>/private</command-name>\n<command-message>private</command-message>\n<command-args>{SECRET}</command-args>', f'<bash-input>echo "{SECRET}" #private</bash-input>',
                      result(f'User has answered your questions: "Which page?"="{SECRET} #private". You can now continue.'), result([{'type': 'text', 'text': f"The user doesn't want to proceed with this tool use. To tell you how to proceed, the user said:\n<private>{SECRET}</private> Stop."}])):
            with self.subTest(typed=typed): self.assertEqual(self.saved((typed,), 'Next step: build the page for 14 March.'), 'Next step: build the page for (private).')
        self.assertEqual(self.saved((result(f'a file of the project: {SECRET} #private'),), 'Next step: build the page for 14 March.'), 'Next step: build the page for 14 March.')

    def test_text_that_only_looks_marked_takes_nothing_away(self):
        for said, step in (('/private/tmp/build.log shows an error in the login page, please fix it', 'fix the error in the login page and run it again'), ('Set up the login page on <private-ip> with the new invoice table.', 'add the invoice table')):
            with self.subTest(said=said): self.assertEqual(self.saved(said, f'Next step: {step}.'), f'Next step: {step}.')
        self.assertIn('(private)', self.saved('Set up <private-ip> for the launch on 14 March. #private', 'Next step: add the footer for 14 March.'))

    def test_long_rows_of_blanks_and_long_open_text_take_no_time(self):
        begun = time.process_time(); self.saved(f'{SECRET} #private', 'Next step: ask' + ' ' * 100000 + '-' + ' - ' * 20000 + ' Nora. ' + ' ' * 50000 + '14 March'); self.assertLess(time.process_time() - begun, 20)
        log = '\n'.join(f'{n} the login page of the shop is slow, page {n} of the login' for n in range(16000)); begun = time.process_time()
        self.saved((log, 'The login page of Marlow is slow. #private'), 'Next step: look why the login page is slow, then write to Marlow.'); self.assertLess(time.process_time() - begun, 20)
        begun = time.process_time(); self.saved('old barn ' + 'wood and stone lamp ' * 50000 + '#private', 'Next step: paint the old barn.'); self.assertLess(time.process_time() - begun, 20)

    def test_what_nobody_typed_is_not_said_openly_and_marks_nothing(self):
        def typed_by_nobody(**more): return {'type': 'user', 'message': {'content': 'The page is due on 14 March.'}, **more}
        note = '<task-notification><result>The page is due on 14 March.</result></task-notification>'; hint = '<system-reminder>The page is due on 14 March.</system-reminder>'
        for row in (typed_by_nobody(isSidechain=True), {'type': 'user', 'message': {'content': note}}, {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'ok'}, {'type': 'text', 'text': hint}]}},
                    {'type': 'user', 'message': {'content': f'{hint} Go on, please.'}}, {'type': 'user', 'message': {'content': 'Another Claude session sent a message:\nThe page is due on 14 March.'}}):
            path = self.chat(('user', f'{SECRET} #private'), ('assistant', 'Fine.')); path.write_text(path.read_text(encoding='utf-8') + json.dumps(row) + '\n' + json.dumps({'type': 'assistant', 'message': {'content': 'Next step: build the page for 14 March.'}}) + '\n', encoding='utf-8')
            core.capture_decisions(self.root, str(path), 'claude')
            with self.subTest(row=row): self.assertIn('Next step: build the page for (private).', core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))
        self.assertEqual(self.saved(note.replace('March', 'March #private'), 'Next step: build the page for 14 March.'), 'Next step: build the page for 14 March.')

    def test_a_report_of_a_helper_does_not_bring_them_back_as_a_rule(self):
        note = '<task-notification><result>It must be ready by 14 March. The footer must stay blue.</result></task-notification>'
        core.capture_decisions(self.root, str(self.chat(('user', f'{SECRET} #private'), ('assistant', 'Fine.'), ('user', note), ('user', 'We must never drop tabs.'), ('assistant', 'Next step: go on.'))), 'claude')
        text = core.task_path(self.root, 'T-1').read_text(encoding='utf-8'); self.assertNotIn('14 March', text); self.assertIn('We must never drop tabs.', text); self.assertIn('footer must stay blue', text)

    def test_a_mark_in_a_message_typed_while_the_assistant_works(self):
        """Claude Code writes such a message as an attachment of the running turn."""
        def queued(text, kind='human'): return json.dumps({'type': 'attachment', 'attachment': {'type': 'queued_command', 'origin': {'kind': kind}, 'commandMode': 'prompt', 'prompt': text}}) + '\n'
        answer = json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Next step: build the page for 14 March.'}]}}) + '\n'
        for rows, kept in ((queued(f'{SECRET} #private'), 'for (private).'), (queued([{'type': 'text', 'text': f'<private>{SECRET}</private> Go on.'}]), 'for (private).'), (queued(f'{SECRET} #private') + queued('You may say 14 March.'), 'for 14 March.'),
                           (queued(f'{SECRET} #private', 'task-notification'), 'for 14 March.')):
            path = self.chat(('user', 'Always use tabs.'), ('assistant', 'Fine.')); path.write_text(path.read_text(encoding='utf-8') + rows + answer, encoding='utf-8'); core.capture_decisions(self.root, str(path), 'claude')
            with self.subTest(rows=rows): self.assertIn('Next step: build the page ' + kept, core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))
            folder = self.root / 'logs'; folder.mkdir(exist_ok=True); path.replace(folder / 'a.jsonl')
            with self.subTest(search=rows): self.assertEqual([hit['snippet'] for hit in core.session_search('build the page', {'claude': folder}, hide_private=True)], [f'Next step: build the page {kept}'])

    def test_only_the_part_that_repeats_is_left_out(self):
        for said, answer, kept in (
                (f'{SECRET} #private', 'Next step: build the page and keep the launch day 14 March secret.', 'Next step: build the page and (private).'),
                (f'{SECRET} #private', 'Next step: release the page after 14 March, then write the news.', 'Next step: release the page after (private), then write the news.'),
                (f'{SECRET} #private', 'I wrote the page. It goes out on 14 March. The footer is open.', 'I wrote the page. It goes out on (private). The footer is open.'),
                (f'{SECRET} #private', 'It goes out on 14 March. Next step: add the footer.', 'Next step: add the footer.'),
                (f'{SECRET} #private', 'Next step: keep the launch day 14 March secret.', ''),  # a step whose text is private is no step
                (f'{SECRET} #private', '14 March!', '')):
            with self.subTest(answer=answer): self.assertEqual(self.saved(said, answer), kept)

    def test_an_answer_about_something_else_is_saved_whole(self):
        for said, answer in (
                (f'{SECRET} #private', 'Next step: add the footer to the page.'),
                ([f'{SECRET} #private', 'Build the launch page for March, day by day.'], 'Next step: test the launch page for March.'),  # said openly as well
                ([f'{SECRET} #private', 'You may say it now: we launch on 14 March.'], 'Next step: write that we launch on 14 March.'),
                ('Do not tell anybody about this. #private', 'Next step: do not forget the footer about cookies.'),
                ('We have 3 customers. #private', 'Next step: fix the 3 tests, then add 8 rows.'), ('We give them 8%. #private', 'Next step: add 8 rows.'), ('It may be late. #private', 'Next step: it may need a footer.'),
                ('yes #private', 'Next step: yes, add the footer.'), ('ok, do it #private', 'Next step: do it again for the footer.'),
                ('Yes, please go on with it. #private', 'Next step: go on with the footer.'), ('thanks #private', 'Next step: add the word thanks.'),
                ('Update the price list for the partners. #private', 'Next step: Update the footer.'),
                ('Publish it on 14 March. #private', 'Next step: publish the footer.'), ('Ask them about the money. #private', 'Next step: ask about the footer.'),
                ('The next step is a secret. #private', 'Next step: add the footer.'), ('<private></private> #private', 'Next step: add the footer.')):
            with self.subTest(said=said): self.assertEqual(self.saved(said, answer), answer)

    def test_words_of_every_work_plan_do_not_make_a_step_unreadable(self):
        for said, answer in (
                ('The customer number 4471 is my cousin.', 'Next step: write a test that no row has an empty customer number.'), ('The beta testers from Oakhaven signed a contract.', 'Next step: invite the beta testers.'),
                ('I leave in May, the dark theme must be ready before.', 'Next step: finish the dark theme.'), ('The sponsor wants telemetry in v2.', 'Next step: write down what changes in v2.'),
                ('Our cousin changed the invoices, so the sum is wrong.', 'Next step: check why the date is wrong.'), ('der kunde Halvensen zahlt nicht', 'Next step: die Seite für den Kunden schneller laden.'),
                ('der chef Dietmar will die preise erhöhen', 'Next step: die Preise in einer Tabelle speichern.'), ('la contraseña del servidor de pruebas la tiene Eulalia', 'Next step: ejecutar las pruebas en el servidor.'), ('later', 'Next step: load the legend later.')):
            with self.subTest(said=said): self.assertEqual(self.saved(f'{said} #private', answer), answer)

    def test_a_sentence_of_such_words_only_is_known_again(self):
        for said, step in (('Sarah Page signed the contract', 'write to Page'), ('the login has no password check', 'add the missing password check to the login'), ('we have no backup of the customer database', 'make a backup of the customer database'),
                           ('all user passwords were in the logs', 'remove the user passwords from the logs'), ('only two customers use the app', 'write to the two customers of the app'), ('die kunden daten sind weg', 'die Kunden Daten sind weg')):
            with self.subTest(said=said): self.assertNotIn(step, self.saved(f'{said} #private', f'Next step: add the footer, then {step}.'))

    def test_five_words_in_a_row_are_a_copy(self):
        long = 'We looked at the table and the page of the shop, and then at the list of the orders. ' * 8 + 'The admin password for the dashboard is on the wall.'
        for said, step in (('the password is the name of my cat', 'change it, because the password is the name of your cat'), (long, 'change the admin password for the dashboard')):
            with self.subTest(said=said[-40:]): self.assertIn('(private)', self.saved(f'{said} #private', f'Next step: add the footer, then {step}.'))

    def test_an_answer_that_is_private_as_a_whole_does_not_replace_the_one_before(self):
        path = self.chat(('user', 'Always use tabs.'), ('assistant', 'Next step: add the footer.'), ('user', f'{SECRET} #private'), ('assistant', 'Next step: keep the launch day 14 March secret.'))
        core.capture_decisions(self.root, str(path), 'claude'); text = core.task_path(self.root, 'T-1').read_text(encoding='utf-8')
        self.assertIn(STEP + 'Next step: add the footer.', text); self.assertNotIn('14 March', text)

    def test_only_the_marks_of_the_user_count(self):
        path = self.chat(('user', 'Always use tabs.'), ('assistant', 'The broken importer cuts each line at #private.'), ('assistant', 'Next step: repair the broken importer.'))
        core.capture_decisions(self.root, str(path), 'claude'); self.assertIn('Next step: repair the broken importer.', core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))

    def test_a_long_private_text_hides_its_names_and_not_every_word(self):
        story = ('Git keeps the notes of this contract: we use git for the drafts. The partner is slow, the reason is money. The right reason must stand in the first draft. Order 25 chairs and 12 lamps for the '
                 'library. The module path is long. The partner Nightingale pays 45000 euros on 14 March. The harbour team wants a blue button near the list. Status: open. The kitchen of the old house is closed.')
        for answer in ('Next step: all 25 names are in git for the right reason.', 'Next step: the module is missing, add a button for the invoices.', 'Next step: ask why the server is slow.'):
            with self.subTest(answer=answer): self.assertEqual(self.saved(f'{story} #private', answer), answer)
        for answer, kept in (('Next step: write to Nightingale and add the footer.', 'Next step: write to (private) and add the footer.'), ('Next step: pay 45,000 today.', 'Next step: (private).'),
                             ('Next step: call on 14 March, then add the footer.', 'Next step: call on (private), then add the footer.'),
                             ('Next step: add the footer; the harbour team wants a blue button there.', 'Next step: add the footer; (private).')):
            with self.subTest(answer=answer): self.assertEqual(self.saved(f'{story} #private', answer), '' if kept == 'Next step: (private).' else kept)

    def test_it_holds_in_the_same_turn_a_later_turn_and_after_a_compact(self):
        path = self.chat(('user', f'{SECRET} #private'), ('assistant', 'I keep that in mind.'), ('user', 'Now the footer.'), ('assistant', 'Next step: add the footer before 14 March.'))
        compact = json.dumps({'type': 'user', 'isCompactSummary': True, 'message': {'content': 'Summary: launch day 14 March.'}}) + '\n'
        path.write_text(path.read_text(encoding='utf-8') + compact + json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Next step: check the footer before 14 March.'}]}}) + '\n', encoding='utf-8')
        core.capture_decisions(self.root, str(path), 'claude'); page = core.task_path(self.root, 'T-1')
        self.assertIn('check the footer before (private)', page.read_text(encoding='utf-8'))
        for text in (core.brief(self.root, 'T-1'), resume.build(self.root, 'T-1', notices=[]), page.read_text(encoding='utf-8')): self.assertNotIn('14 March', text)
        before = page.read_bytes(); core.capture_decisions(self.root, str(path), 'claude'); self.assertEqual(page.read_bytes(), before)

    def test_a_mark_before_the_part_of_a_large_log_that_is_read(self):
        filler = [('user', 'Look at the next file, please. ' + 'x' * 400), ('assistant', 'I looked at it.')] * 40
        path = self.chat(('user', f'{SECRET} #Private'), *filler, ('user', 'Now the footer.'), ('assistant', 'Next step: add the footer before 14 March.'))
        with mock.patch.object(transcripts, 'LIMIT', 4000), mock.patch.object(transcripts, 'TAIL', 3000): core.capture_decisions(self.root, str(path), 'claude')
        text = core.task_path(self.root, 'T-1').read_text(encoding='utf-8')
        self.assertIn('Next step: add the footer before (private)', text); self.assertNotIn('14 March', text)

    def test_the_tool_of_the_assistant_does_not_find_them(self):
        folder = self.root / 'logs'; folder.mkdir()
        self.chat(('user', 'We build the launch page.'), ('user', f'{SECRET} #private'), ('assistant', 'The launch page is planned. The launch day is 14 March.')).rename(folder / 'a.jsonl')
        self.assertIn('14 March', json.dumps(core.session_search('launch', {'claude': folder})))  # the log itself is not changed
        found = core.session_search('launch', {'claude': folder}, hide_private=True)
        self.assertEqual(sorted(hit['snippet'] for hit in found), ['The launch page is planned. (private)', 'We build the launch page.'])
        self.assertEqual(core.session_search('14 March', {'claude': folder}, hide_private=True), [])

    def test_the_tool_knows_who_said_it(self):
        folder = self.root / 'logs'; folder.mkdir(); answer = 'The launch page is planned for 14 March.'
        logs = {'claude': [{'type': 'user', 'message': {'content': f'{SECRET} #private'}}, {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'date: 14 March'}]}},
                           {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': answer}]}}],  # what a tool printed is not said by the user
                'codex': [{'type': 'event_msg', 'payload': {'type': 'user_message', 'message': f'{SECRET} #private'}}, {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': answer}}],
                'cursor': [{'role': 'user', 'message': {'content': f'{SECRET} #private'}}, {'role': 'assistant', 'message': {'content': [{'type': 'text', 'text': answer}]}}],
                'gemini': [{'id': 'u', 'type': 'user', 'content': f'{SECRET} #private'}, {'id': 'a', 'type': 'gemini', 'content': [{'text': answer}]}]}
        for tool, rows in logs.items():
            place = folder / tool; place.mkdir(); (place / 'a.jsonl').write_text('\n'.join(map(json.dumps, rows)), encoding='utf-8')
            with self.subTest(tool=tool): self.assertEqual([hit['snippet'] for hit in core.session_search('launch page', {tool: place}, hide_private=True)], ['The launch page is planned for (private).'])


if __name__ == '__main__':
    unittest.main()
