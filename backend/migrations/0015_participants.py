from tortoise import migrations
from tortoise.migrations import operations as ops
from app.domains.library.models import RecordingEventKind
from tortoise.fields.base import OnDelete
from uuid import uuid4
from tortoise import fields
from tortoise.indexes import Index

class Migration(migrations.Migration):
    dependencies = [('models', '0014_ai_usage')]

    initial = False

    operations = [
        ops.CreateModel(
            name='Participant',
            fields=[
                ('id', fields.UUIDField(primary_key=True, default=uuid4, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(db_index=True, auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('organization', fields.ForeignKeyField('models.Organization', source_field='organization_id', db_constraint=True, to_field='id', related_name='participants', on_delete=OnDelete.CASCADE)),
                ('user', fields.ForeignKeyField('models.User', source_field='user_id', null=True, db_constraint=True, to_field='id', related_name='participants', on_delete=OnDelete.SET_NULL)),
                ('name', fields.CharField(max_length=128)),
                ('name_key', fields.CharField(max_length=128)),
                ('description', fields.TextField(default='', unique=False)),
                ('created_by', fields.ForeignKeyField('models.User', source_field='created_by_id', null=True, db_constraint=True, to_field='id', related_name='created_participants', on_delete=OnDelete.SET_NULL)),
            ],
            options={'table': 'participant', 'app': 'models', 'unique_together': (('organization', 'user'),), 'indexes': [Index(fields=['organization_id', 'name_key'])], 'pk_attr': 'id', 'table_description': 'A person who took part in recorded meetings. Internal: linked to a member (`user`), one per member, created and'},
            bases=['BaseModel'],
        ),
        ops.AddField(
            model_name='Recording',
            name='participants',
            field=fields.ManyToManyField('models.Participant', unique=True, db_constraint=True, through='recording_participant', forward_key='participant_id', backward_key='recording_id', related_name='recordings', on_delete=OnDelete.CASCADE),
        ),
        # PostgreSQL does not index foreign keys: backs participant -> recordings lookups (as for recording_tag).
        ops.RunSQL(
            'CREATE INDEX IF NOT EXISTS recording_participant_participant_id ON recording_participant (participant_id)',
            reverse_sql='DROP INDEX IF EXISTS recording_participant_participant_id',
        ),
        ops.AlterField(
            model_name='RecordingEvent',
            name='kind',
            field=fields.CharEnumField(description='CREATED: created\nUPLOADED: uploaded\nTRANSCRIBED: transcribed\nFAILED: failed\nRENAMED: renamed\nMOVED: moved\nTAGGED: tagged\nPARTICIPANTS: participants\nSHARED: shared\nUNSHARED: unshared\nRESULT_CREATED: result_created\nRESTORED: restored\nDELETED: deleted', enum_type=RecordingEventKind, max_length=32),
        ),
    ]
