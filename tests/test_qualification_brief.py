"""Ordinary fictional decisions: do not assert semantic equivalence of paraphrases."""
from test_ws import Base
from ws import core, resume


class QualificationBriefTests(Base):
    def test_qualifications_survive_or_full_record_is_named(self):
        cases = (
            ("Display the result in kilograms, not grams.", "kilograms, not grams."),
            ("Keep one decimal place unless the quantity is zero.", "unless the quantity is zero."),
            ("Use the indoor entrance only if the west door is closed.", "only if the west door is closed."),
            ("Keep 12 seats available, except the two reserved for interpreters.", "except the two reserved for interpreters."),
            ("Do not use the afternoon timetable until the morning rehearsal ends.", "until the morning rehearsal ends."),
        )
        intro = ("The printed example includes a calendar, an agenda, the venue name, "
                 "a list of room labels, a display legend, and a short introduction to the fictional event. "
                 "The editor checks these details alongside the annotated schedule, "
                 "then reads the final instruction before preparing the next edition. ")
        for index, (note, qualification) in enumerate(cases):
            for long in (False, True):
                task = f'QUAL-{index}-{int(long)}'
                with self.subTest(task=task, long=long):
                    full = (intro * 4 if long else "") + note
                    core.task_new(self.root, task, "Fictional event note")
                    core.claim(self.root, task, 'fixture')
                    core.remember(self.root, full, task)
                    text = resume.brief_with_commands(self.root, core.brief(self.root, task))
                    record = core.task_read(self.root, task, ['Handoff'])
                    # The complete qualification must still be retrievable in the
                    # actual task record, not only in the original test input.
                    self.assertIn(qualification, str(record))
                    if qualification not in text:
                        self.assertTrue(
                            f'[truncated: ws task show {task}]' in text or
                            f'older items: ws task show {task} --item N)' in text,
                            text,
                        )
