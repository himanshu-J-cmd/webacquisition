import * as iam from 'aws-cdk-lib/aws-iam';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';

export interface ServiceRoleProps {
  serviceName: string;
  l1Bucket?: s3.IBucket;
  l2Bucket?: s3.IBucket;
  tables?: dynamodb.ITable[];
  secrets?: secretsmanager.ISecret[];
}

export function createTaskRole(scope: Construct, props: ServiceRoleProps): iam.Role {
  const role = new iam.Role(scope, `${props.serviceName}TaskRole`, {
    assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com'),
    description: `Task role for ${props.serviceName}`,
  });

  if (props.l1Bucket) {
    props.l1Bucket.grantReadWrite(role);
  }
  if (props.l2Bucket) {
    props.l2Bucket.grantReadWrite(role);
  }
  for (const table of props.tables ?? []) {
    table.grantReadWriteData(role);
  }
  for (const secret of props.secrets ?? []) {
    secret.grantRead(role);
  }

  role.addManagedPolicy(
    iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AmazonECSTaskExecutionRolePolicy'),
  );

  return role;
}
