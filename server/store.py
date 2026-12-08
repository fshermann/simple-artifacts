import json
import os
from uuid import uuid4
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import Column, Float, Integer, MetaData, String, Table, Text, create_engine, select

schema = MetaData()
artifacts = Table('artifacts', schema,
    Column('slug', String(63), primary_key=True), Column('share_key', String(64), unique=True),
    Column('object_key', Text, nullable=False), Column('queries', Text, nullable=False),
    Column('minutes', Integer, nullable=False), Column('due', Float),
    Column('refreshed_at', String(64), nullable=False), Column('error', Text))


class Catalog:
    def __init__(self, url):
        self.db = create_engine(url)
        schema.create_all(self.db)

    def get(self, **where):
        with self.db.connect() as c:
            return c.execute(select(artifacts).filter_by(**where)).mappings().one_or_none()

    def due(self, timestamp):
        with self.db.connect() as c:
            return c.scalars(select(artifacts.c.slug).where(artifacts.c.due <= timestamp)).all()

    def save(self, slug, new=False, **fields):
        stmt = artifacts.insert().values(slug=slug) if new else artifacts.update().where(artifacts.c.slug == slug)
        with self.db.begin() as c:
            c.execute(stmt.values(**fields))


class Objects:
    def __init__(self):
        self.bucket = os.environ['S3_BUCKET']
        self.client = boto3.client('s3', endpoint_url=os.getenv('S3_ENDPOINT_URL') or None,
            region_name=os.getenv('AWS_DEFAULT_REGION', 'us-east-1'),
            config=Config(s3={'addressing_style': os.getenv('S3_ADDRESSING_STYLE', 'auto')},
                          connect_timeout=5, read_timeout=20, retries={'max_attempts': 2}))
        if os.getenv('CREATE_BUCKET') == '1':
            try:
                self.client.head_bucket(Bucket=self.bucket)
            except ClientError as exc:
                if exc.response['ResponseMetadata']['HTTPStatusCode'] != 404:
                    raise
                self.client.create_bucket(Bucket=self.bucket)

    def put(self, slug, html, snapshot):
        key = f'artifacts/{slug}/{uuid4().hex}.json'
        self.client.put_object(Bucket=self.bucket, Key=key, ContentType='application/json',
            Body=json.dumps({'html': html, 'snapshot': snapshot}).encode())
        return key

    def read(self, key):
        body = self.client.get_object(Bucket=self.bucket, Key=key)['Body']
        try:
            return json.load(body)
        finally:
            body.close()
